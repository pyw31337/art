// 애플 온디바이스 AI(Foundation Models)로 도슨트 문장을 구어체로 다듬는 도구.
// 요구: macOS 26 이상, Apple Intelligence 켜짐(시스템 설정 → Apple Intelligence 및 Siri), Xcode 26 명령행 도구.
// 빌드:  swiftc -O -parse-as-library scripts/apple/docent_rewrite.swift -o ~/.letsart/bin/docent_rewrite
// 사용:  echo '[{"id":"x","prompt":"..."}]' | ~/.letsart/bin/docent_rewrite instructions.txt
//        → 한 줄에 하나씩 {"id":..,"text":..} 또는 {"id":..,"error":..} (JSON Lines)
// 비용 0원, 인터넷 연결 불필요 (모델이 맥 안에서 돈다).
import Foundation
import FoundationModels

struct Job: Codable { let id: String; let prompt: String }
struct Out: Codable { let id: String; let text: String?; let error: String? }

@main
struct DocentRewrite {
    static func main() async {
        let model = SystemLanguageModel.default
        guard case .available = model.availability else {
            FileHandle.standardError.write("Apple Intelligence 모델을 쓸 수 없습니다: \(model.availability)\n".data(using: .utf8)!)
            exit(2)
        }
        var instructions = ""
        if CommandLine.arguments.count > 1, let s = try? String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8) {
            instructions = s
        }
        let input = FileHandle.standardInput.readDataToEndOfFile()
        guard let jobs = try? JSONDecoder().decode([Job].self, from: input) else {
            FileHandle.standardError.write("입력 JSON 을 읽지 못했습니다\n".data(using: .utf8)!)
            exit(1)
        }
        let enc = JSONEncoder()
        for job in jobs {
            var out: Out
            do {
                // 작품마다 새 세션 (앞 작품 내용이 섞이지 않게, 컨텍스트 4K 토큰 안에서)
                let session = LanguageModelSession(instructions: instructions)
                let r = try await session.respond(to: job.prompt, options: GenerationOptions(temperature: 0.4))
                out = Out(id: job.id, text: r.content, error: nil)
            } catch {
                out = Out(id: job.id, text: nil, error: String(describing: error))
            }
            if let d = try? enc.encode(out), let line = String(data: d, encoding: .utf8) {
                print(line)
                fflush(stdout)
            }
        }
    }
}
