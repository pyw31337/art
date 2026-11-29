"""
Cloudflare R2 업로드 (S3 호환 API) + 무료 티어 예산 관리.

자격 증명은 저장소에 두지 않는다. 다음 중 하나로 넣는다.
  1) 환경변수 R2_ENDPOINT, R2_ACCESS_KEY, R2_SECRET_KEY (선택: R2_BUCKET, R2_PUBLIC_BASE)
  2) ~/.letsart/r2.env 파일 (KEY=VALUE 줄)
GitHub Actions 에서는 저장소 Secrets 로 같은 이름을 넣는다.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_BUCKET = "letsart-masterpieces"
DEFAULT_PUBLIC = "https://pub-685f237e5a544431bee558c5b29f3291.r2.dev"


def _load_env_file():
    p = Path.home() / ".letsart" / "r2.env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def public_base() -> str:
    _load_env_file()
    return (os.environ.get("R2_PUBLIC_BASE") or DEFAULT_PUBLIC).rstrip("/")


def public_url(key: str) -> str:
    return f"{public_base()}/{key}"


def normalize_endpoint(ep: str) -> str:
    """흔한 입력 실수를 바로잡는다: 계정 ID 만 넣음, https:// 빠짐, 버킷 경로·슬래시가 붙음, 따옴표·공백."""
    import re
    ep = (ep or "").strip().strip('"').strip("'").strip()
    if not ep:
        return ""
    if re.fullmatch(r"[0-9a-f]{32}", ep):
        return f"https://{ep}.r2.cloudflarestorage.com"
    if not ep.startswith(("http://", "https://")):
        ep = "https://" + ep
    m = re.match(r"(https?://[^/]+)", ep)  # https://<id>.r2.cloudflarestorage.com/letsart-masterpieces → 버킷 경로 제거
    return m.group(1) if m else ep


class R2:
    """boto3 기반 업로더. 자격 증명이 없으면 available=False 로 두고 호출부가 외장하드 저장만 하도록 한다."""

    def __init__(self):
        _load_env_file()
        self.bucket = os.environ.get("R2_BUCKET", DEFAULT_BUCKET)
        self.client = None
        self.reason = ""
        ep, ak, sk = ((os.environ.get(k) or "").strip() for k in ("R2_ENDPOINT", "R2_ACCESS_KEY", "R2_SECRET_KEY"))
        ep = normalize_endpoint(ep)
        if ep and "r2.cloudflarestorage.com" not in ep:
            self.reason = ("R2_ENDPOINT 에 S3 API 주소가 아닌 값이 들어 있습니다 (예: 공개 주소 r2.dev). "
                           "Cloudflare R2 → 버킷 → 설정의 'S3 API' 주소 https://<계정ID>.r2.cloudflarestorage.com 를 넣어 주세요.")
            return
        if not (ep and ak and sk):
            self.reason = "R2 자격 증명 없음 (R2_ENDPOINT / R2_ACCESS_KEY / R2_SECRET_KEY)"
            return
        try:
            import boto3
            from botocore.config import Config
        except ImportError:
            self.reason = "boto3 미설치 (pip3 install boto3)"
            return
        try:
            self.client = boto3.client("s3", endpoint_url=ep, aws_access_key_id=ak, aws_secret_access_key=sk,
                                       region_name="auto", config=Config(retries={"max_attempts": 5, "mode": "standard"}))
        except ValueError:
            # 값 자체는 비밀이라 출력하지 않고 형식만 알려준다
            self.reason = ("R2_ENDPOINT 형식이 올바르지 않습니다. 'https://<계정ID 32자리>.r2.cloudflarestorage.com' 형태여야 합니다 "
                           f"(지금 값: {len(ep)}자, https:// 로 시작 {ep.startswith('https://')}, r2.cloudflarestorage.com 포함 {'r2.cloudflarestorage.com' in ep})")

    @property
    def available(self) -> bool:
        return self.client is not None

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)  # Class B
            return True
        except ClientError:
            return False

    def put(self, key: str, data: bytes, content_type: str) -> bool:
        """이미 있으면 올리지 않는다 (SHA-256 키라 내용이 같음). 실제로 올렸으면 True."""
        if self.exists(key):
            return False
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type,
                               CacheControl="public, max-age=31536000, immutable")  # Class A
        return True

    def iter_objects(self, prefix: str = ""):
        """(key, size) 를 차례로. 1,000개당 Class A 1회."""
        token = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": prefix, "MaxKeys": 1000}
            if token:
                kw["ContinuationToken"] = token
            r = self.client.list_objects_v2(**kw)
            for o in r.get("Contents", []):
                yield o["Key"], o["Size"]
            if not r.get("IsTruncated"):
                return
            token = r["NextContinuationToken"]

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()  # Class B

    def overwrite(self, key: str, data: bytes, content_type: str):
        """같은 주소에 새 내용으로 덮어쓴다 (사이트 주소가 바뀌지 않게). 호출 전에 반드시 원본 백업을 확인할 것."""
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type,
                               CacheControl="public, max-age=604800")

    def measure(self, prefix: str = "", breakdown: dict | None = None) -> tuple[int, int]:
        """버킷 전체(또는 prefix) 객체 수와 총 바이트. ListObjectsV2 는 1,000개당 Class A 1회.
        breakdown 을 주면 폴더(앞 경로)·확장자별 {개수, 바이트} 를 채운다 → 무엇이 용량을 차지하는지 확인용."""
        total = count = 0
        token = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": prefix, "MaxKeys": 1000}
            if token:
                kw["ContinuationToken"] = token
            r = self.client.list_objects_v2(**kw)
            for o in r.get("Contents", []):
                total += o["Size"]
                count += 1
                if breakdown is not None:
                    key = o["Key"]
                    parts = key.split("/")
                    folder = "/".join(parts[:3]) if key.startswith("att/") else (parts[0] if len(parts) > 1 else "(루트)")
                    ext = key.rsplit(".", 1)[-1].lower() if "." in parts[-1] else "-"
                    b = breakdown.setdefault(f"{folder} · .{ext}", {"objects": 0, "bytes": 0})
                    b["objects"] += 1
                    b["bytes"] += o["Size"]
            if not r.get("IsTruncated"):
                return count, total
            token = r["NextContinuationToken"]
