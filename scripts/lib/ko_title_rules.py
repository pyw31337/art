"""
작품 영어 제목 → 한국어 제목 (확실한 경우에만)

원칙: 틀린 한국어 제목보다 원제가 낫다. 그래서
  1) 미술관·교과서에서 굳어진 정형 제목(성모자·수태고지·자화상·남자의 초상…)은 통째로 옮기고
  2) 단순한 구조('A with B', 'A of B', 'A and B', 'A in B')는 단어가 모두 사전에 있을 때만 옮기며
  3) 하나라도 모르는 단어(인명·지명 등)가 있으면 None — 원제를 그대로 둔다.
(예전 규칙 생성기는 'Portrait of Henry VIII' → '초상', 'Young Woman at an Open Half Door' → '여인' 처럼
 제목을 한 단어로 줄여 틀린 정보를 만들었다 — 2026-12-03 교체)
"""
from __future__ import annotations

import re

# ── 통째로 옮기는 정형 제목 (소문자·관사·마침표 무시)
EXACT = {
    "self-portrait": "자화상", "self portrait": "자화상", "portrait": "초상", "untitled": "무제", "landscape": "풍경", "still life": "정물", "study": "습작",
    "portrait of a man": "남자의 초상", "portrait of a woman": "여인의 초상", "portrait of a lady": "귀부인의 초상", "portrait of a gentleman": "신사의 초상",
    "portrait of a young man": "젊은 남자의 초상", "portrait of a young woman": "젊은 여인의 초상", "portrait of a boy": "소년의 초상", "portrait of a girl": "소녀의 초상",
    "portrait of an old man": "노인의 초상", "portrait of an old woman": "노부인의 초상", "portrait of a child": "아이의 초상", "portrait of a young girl": "어린 소녀의 초상",
    "portrait of the artist": "화가의 초상", "portrait of the artist's wife": "화가 부인의 초상", "portrait of the artist's mother": "화가 어머니의 초상",
    "portrait of a man in armor": "갑옷을 입은 남자의 초상", "portrait of a man in armour": "갑옷을 입은 남자의 초상", "portrait of a cleric": "성직자의 초상",
    "head of a woman": "여인의 두상", "head of a man": "남자의 두상", "head of a girl": "소녀의 두상", "head of a boy": "소년의 두상", "head of an old man": "노인의 두상",
    "head of a young woman": "젊은 여인의 두상", "head of christ": "그리스도의 두상", "head of a child": "아이의 두상", "bust of a woman": "여인의 흉상", "bust of a man": "남자의 흉상",
    "madonna and child": "성모자", "virgin and child": "성모자", "the virgin and child": "성모자", "the madonna and child": "성모자",
    "madonna and child with saints": "성인들과 함께 있는 성모자", "virgin and child with saints": "성인들과 함께 있는 성모자",
    "madonna and child with two angels": "두 천사와 함께 있는 성모자", "virgin and child with angels": "천사들과 함께 있는 성모자", "madonna and child with angels": "천사들과 함께 있는 성모자",
    "virgin and child with saint john the baptist": "세례자 성 요한과 함께 있는 성모자", "madonna and child with the infant saint john": "어린 세례자 요한과 함께 있는 성모자",
    "virgin and child enthroned": "옥좌의 성모자", "madonna and child enthroned": "옥좌의 성모자", "virgin and child with saint anne": "성 안나와 함께 있는 성모자",
    "holy family": "성가족", "the holy family": "성가족", "holy family with saint john": "성 요한과 함께 있는 성가족", "the holy family with saint john the baptist": "세례자 성 요한과 함께 있는 성가족",
    "annunciation": "수태고지", "the annunciation": "수태고지", "crucifixion": "십자가 처형", "the crucifixion": "십자가 처형", "christ on the cross": "십자가 위의 그리스도",
    "christ crucified": "십자가에 못 박힌 그리스도", "the crucified christ": "십자가에 못 박힌 그리스도", "the nativity": "그리스도의 탄생", "nativity": "그리스도의 탄생",
    "adoration of the magi": "동방박사의 경배", "the adoration of the magi": "동방박사의 경배", "adoration of the shepherds": "목자들의 경배", "the adoration of the shepherds": "목자들의 경배",
    "adoration of the child": "아기 예수 경배", "the adoration of the child": "아기 예수 경배", "pietà": "피에타", "pieta": "피에타", "the pietà": "피에타", "the pieta": "피에타",
    "entombment": "그리스도의 매장", "the entombment": "그리스도의 매장", "the entombment of christ": "그리스도의 매장", "lamentation": "그리스도의 죽음을 애도함",
    "the lamentation": "그리스도의 죽음을 애도함", "lamentation over the dead christ": "죽은 그리스도를 애도함", "the lamentation over the dead christ": "죽은 그리스도를 애도함",
    "deposition": "십자가에서 내려지심", "the deposition": "십자가에서 내려지심", "descent from the cross": "십자가에서 내려지심", "the descent from the cross": "십자가에서 내려지심",
    "resurrection": "부활", "the resurrection": "부활", "the resurrection of christ": "그리스도의 부활", "ascension": "승천", "the ascension": "그리스도의 승천",
    "assumption of the virgin": "성모 승천", "the assumption of the virgin": "성모 승천", "the assumption": "성모 승천", "coronation of the virgin": "성모 대관", "the coronation of the virgin": "성모 대관",
    "the last supper": "최후의 만찬", "last supper": "최후의 만찬", "the last judgment": "최후의 심판", "last judgment": "최후의 심판", "the last judgement": "최후의 심판",
    "flight into egypt": "이집트로의 피신", "the flight into egypt": "이집트로의 피신", "rest on the flight into egypt": "이집트로 피신 중의 휴식", "the rest on the flight into egypt": "이집트로 피신 중의 휴식",
    "presentation in the temple": "성전 봉헌", "the presentation in the temple": "성전 봉헌", "the visitation": "성모의 엘리사벳 방문", "visitation": "성모의 엘리사벳 방문",
    "baptism of christ": "그리스도의 세례", "the baptism of christ": "그리스도의 세례", "ecce homo": "이 사람을 보라(에케 호모)", "christ carrying the cross": "십자가를 진 그리스도",
    "christ before pilate": "빌라도 앞의 그리스도", "the betrayal of christ": "그리스도의 배신", "the agony in the garden": "겟세마네 동산의 기도", "agony in the garden": "겟세마네 동산의 기도",
    "noli me tangere": "나를 붙잡지 마라(놀리 메 탄제레)", "supper at emmaus": "엠마오의 저녁 식사", "the supper at emmaus": "엠마오의 저녁 식사", "the road to calvary": "골고다 언덕으로 가는 길",
    "the transfiguration": "그리스도의 변모", "transfiguration": "그리스도의 변모", "the mocking of christ": "조롱당하는 그리스도", "salvator mundi": "구세주(살바토르 문디)",
    "saint sebastian": "성 세바스티아노", "st. sebastian": "성 세바스티아노", "the martyrdom of saint sebastian": "성 세바스티아노의 순교", "saint jerome": "성 히에로니무스", "st. jerome": "성 히에로니무스",
    "saint jerome in his study": "서재의 성 히에로니무스", "saint jerome in the wilderness": "광야의 성 히에로니무스", "saint john the baptist": "세례자 성 요한", "st. john the baptist": "세례자 성 요한",
    "saint francis": "아시시의 성 프란치스코", "saint francis of assisi": "아시시의 성 프란치스코", "st. francis": "아시시의 성 프란치스코", "saint peter": "성 베드로", "st. peter": "성 베드로",
    "saint paul": "성 바오로", "st. paul": "성 바오로", "saint catherine": "성녀 가타리나", "saint catherine of alexandria": "알렉산드리아의 성녀 가타리나", "saint mary magdalene": "성녀 마리아 막달레나",
    "mary magdalene": "마리아 막달레나", "the penitent magdalene": "참회하는 마리아 막달레나", "penitent magdalene": "참회하는 마리아 막달레나", "saint george and the dragon": "성 게오르기우스와 용",
    "saint george": "성 게오르기우스", "saint michael": "대천사 미카엘", "saint anthony": "성 안토니우스", "the temptation of saint anthony": "성 안토니우스의 유혹",
    "saint john the evangelist": "복음사가 성 요한", "saint luke": "성 루카", "saint mark": "성 마르코", "saint matthew": "성 마태오", "saint andrew": "성 안드레아", "saint james": "성 야고보",
    "saint lucy": "성녀 루치아", "saint barbara": "성녀 바르바라", "saint agnes": "성녀 아녜스", "saint cecilia": "성녀 체칠리아", "saint margaret": "성녀 마르가리타", "saint dominic": "성 도미니코",
    "saint christopher": "성 크리스토포로", "saint nicholas": "성 니콜라오", "saint augustine": "성 아우구스티노", "saint ursula": "성녀 우르술라", "saint joseph": "성 요셉", "saint anne": "성 안나",
    "the four evangelists": "네 복음사가", "christ": "그리스도", "the virgin": "성모", "madonna": "성모", "angel": "천사", "an angel": "천사", "two angels": "두 천사", "the archangel gabriel": "대천사 가브리엘",
    "venus": "베누스(비너스)", "venus and cupid": "베누스와 쿠피도", "venus and adonis": "베누스와 아도니스", "mars and venus": "마르스와 베누스", "venus and mars": "베누스와 마르스",
    "the toilet of venus": "베누스의 단장", "the birth of venus": "베누스의 탄생", "the judgment of paris": "파리스의 심판", "judgement of paris": "파리스의 심판", "the judgement of paris": "파리스의 심판",
    "leda and the swan": "레다와 백조", "danaë": "다나에", "danae": "다나에", "diana and actaeon": "디아나와 악타이온", "diana and callisto": "디아나와 칼리스토", "the rape of europa": "에우로페의 납치",
    "bacchus": "바쿠스", "bacchus and ariadne": "바쿠스와 아리아드네", "apollo and daphne": "아폴론과 다프네", "perseus and andromeda": "페르세우스와 안드로메다", "pan and syrinx": "판과 시링크스",
    "cupid and psyche": "쿠피도와 프시케", "psyche": "프시케", "cupid": "쿠피도", "flora": "플로라", "minerva": "미네르바", "juno": "유노", "mercury": "메르쿠리우스", "neptune": "넵투누스",
    "medusa": "메두사", "the head of medusa": "메두사의 머리", "head of medusa": "메두사의 머리", "narcissus": "나르키소스", "orpheus": "오르페우스", "orpheus and eurydice": "오르페우스와 에우리디케",
    "lucretia": "루크레티아", "cleopatra": "클레오파트라", "the death of cleopatra": "클레오파트라의 죽음", "judith": "유디트", "judith with the head of holofernes": "홀로페르네스의 머리를 든 유디트",
    "david and goliath": "다윗과 골리앗", "david with the head of goliath": "골리앗의 머리를 든 다윗", "salome": "살로메", "salome with the head of saint john the baptist": "세례자 요한의 머리를 든 살로메",
    "susanna and the elders": "수산나와 장로들", "lot and his daughters": "롯과 그의 딸들", "the sacrifice of isaac": "이삭의 희생", "abraham and isaac": "아브라함과 이삭", "adam and eve": "아담과 하와",
    "the expulsion from paradise": "낙원에서의 추방", "the prodigal son": "탕자", "the return of the prodigal son": "탕자의 귀환", "the good samaritan": "선한 사마리아인", "moses": "모세",
    "the finding of moses": "모세의 발견", "tobias and the angel": "토비아와 천사", "jacob's dream": "야곱의 꿈", "the tower of babel": "바벨탑", "noah's ark": "노아의 방주", "the flood": "대홍수",
    "the four seasons": "사계", "spring": "봄", "summer": "여름", "autumn": "가을", "fall": "가을", "winter": "겨울", "winter landscape": "겨울 풍경", "summer landscape": "여름 풍경", "spring landscape": "봄 풍경",
    "autumn landscape": "가을 풍경", "mountain landscape": "산 풍경", "river landscape": "강 풍경", "landscape with a river": "강이 있는 풍경", "landscape with cattle": "소가 있는 풍경",
    "landscape with figures": "인물이 있는 풍경", "wooded landscape": "숲 풍경", "coastal landscape": "해안 풍경", "evening landscape": "저녁 풍경", "moonlit landscape": "달빛 풍경",
    "italian landscape": "이탈리아 풍경", "classical landscape": "고전 풍경", "seascape": "바다 풍경", "marine": "바다 풍경", "the sea": "바다", "sunset": "해 질 녘", "sunrise": "해돋이",
    "moonlight": "달빛", "the storm": "폭풍", "storm at sea": "바다의 폭풍", "shipwreck": "난파", "a shipwreck": "난파", "the shipwreck": "난파", "ships in a calm": "잔잔한 바다의 배들",
    "still life with fruit": "과일 정물", "still life with flowers": "꽃 정물", "still life with fruit and flowers": "과일과 꽃 정물", "still life with flowers and fruit": "꽃과 과일 정물",
    "flower still life": "꽃 정물", "fruit still life": "과일 정물", "still life with fish": "생선 정물", "still life with game": "사냥감 정물", "still life with lemons": "레몬 정물",
    "still life with apples": "사과 정물", "still life with grapes": "포도 정물", "still life with a skull": "해골이 있는 정물", "vanitas still life": "바니타스 정물", "vanitas": "바니타스",
    "flowers in a vase": "꽃병의 꽃", "a vase of flowers": "꽃병의 꽃", "vase of flowers": "꽃병의 꽃", "flowers": "꽃", "roses": "장미", "sunflowers": "해바라기", "irises": "붓꽃", "peonies": "모란",
    "water lilies": "수련", "the bathers": "목욕하는 사람들", "bathers": "목욕하는 사람들", "nude": "누드", "reclining nude": "누워 있는 누드", "seated nude": "앉아 있는 누드", "standing nude": "서 있는 누드",
    "female nude": "여성 누드", "male nude": "남성 누드", "the kiss": "키스", "the dance": "춤", "dancers": "무희들", "the dancers": "무희들", "ballet dancers": "발레 무희들",
    "interior": "실내", "an interior": "실내", "the artist's studio": "화가의 작업실", "the studio": "작업실", "the reader": "책 읽는 사람", "woman reading": "책 읽는 여인", "girl reading": "책 읽는 소녀",
    "the letter": "편지", "the love letter": "연애편지", "woman sewing": "바느질하는 여인", "the lacemaker": "레이스 뜨는 여인", "the cook": "요리사", "the kitchen": "부엌", "the market": "시장",
    "village street": "마을 길", "the harbor": "항구", "the harbour": "항구", "harbor scene": "항구 풍경", "harbour scene": "항구 풍경", "the bridge": "다리", "the mill": "풍차", "windmill": "풍차",
    "the windmill": "풍차", "the church": "교회", "a church": "교회", "cathedral": "대성당", "the cathedral": "대성당", "ruins": "폐허", "the ruins": "폐허", "landscape with ruins": "폐허가 있는 풍경",
    "the garden": "정원", "a garden": "정원", "the park": "공원", "the forest": "숲", "the woods": "숲", "forest interior": "숲속", "the river": "강", "the lake": "호수", "the beach": "해변", "the coast": "해안",
    "the valley": "계곡", "mountains": "산", "the mountains": "산", "waterfall": "폭포", "the waterfall": "폭포", "a waterfall": "폭포", "snow": "눈", "snow scene": "눈 풍경", "winter scene": "겨울 풍경",
    "horses": "말", "horse": "말", "the horse": "말", "a horse": "말", "cows": "소", "cattle": "소 떼", "sheep": "양", "dogs": "개", "a dog": "개", "the dog": "개", "cat": "고양이", "a cat": "고양이",
    "birds": "새", "the hunt": "사냥", "hunting scene": "사냥 장면", "the hunters": "사냥꾼들", "battle scene": "전투 장면", "the battle": "전투", "a battle": "전투", "cavalry battle": "기병 전투",
    "the card players": "카드놀이 하는 사람들", "card players": "카드놀이 하는 사람들", "the musicians": "악사들", "the concert": "연주회", "the lute player": "류트 연주자", "the violinist": "바이올린 연주자",
    "the fortune teller": "점쟁이", "the drinkers": "술 마시는 사람들", "the smoker": "담배 피우는 사람", "the tavern": "주점", "peasants": "농민들", "peasant woman": "농부 여인", "the harvest": "수확",
    "the harvesters": "추수하는 사람들", "the gleaners": "이삭 줍는 사람들", "the sower": "씨 뿌리는 사람", "the shepherd": "목동", "shepherdess": "양치기 소녀", "the shepherdess": "양치기 소녀",
    "mother and child": "어머니와 아이", "the mother": "어머니", "the family": "가족", "children": "아이들", "two children": "두 아이", "the artist's son": "화가의 아들", "the artist's daughter": "화가의 딸",
    "young woman": "젊은 여인", "a young woman": "젊은 여인", "old woman": "노부인", "an old woman": "노부인", "old man": "노인", "an old man": "노인", "young man": "젊은 남자", "a young man": "젊은 남자",
    "girl": "소녀", "a girl": "소녀", "boy": "소년", "a boy": "소년", "woman": "여인", "a woman": "여인", "man": "남자", "a man": "남자", "the philosopher": "철학자", "a philosopher": "철학자",
    "the scholar": "학자", "melancholy": "멜랑콜리", "allegory": "알레고리", "an allegory": "알레고리", "allegory of vanity": "허영의 알레고리", "allegory of fortune": "운명의 알레고리",
    "allegory of music": "음악의 알레고리", "allegory of painting": "회화의 알레고리", "allegory of spring": "봄의 알레고리", "allegory of winter": "겨울의 알레고리", "allegory of summer": "여름의 알레고리",
    "allegory of autumn": "가을의 알레고리", "allegory of peace": "평화의 알레고리", "allegory of justice": "정의의 알레고리", "allegory of faith": "신앙의 알레고리", "allegory of charity": "자비의 알레고리",
    "charity": "자비", "faith": "신앙", "hope": "희망", "justice": "정의", "prudence": "현명", "fortitude": "용기", "temperance": "절제", "fame": "명성", "time": "시간", "death": "죽음", "love": "사랑",
    "the five senses": "오감", "sight": "시각", "hearing": "청각", "touch": "촉각", "taste": "미각", "smell": "후각", "the triumph of death": "죽음의 승리", "dance of death": "죽음의 무도",
    "sketchbook": "스케치북", "sketch": "스케치", "a sketch": "스케치", "drawing": "드로잉", "figure study": "인물 습작", "study of a head": "두상 습작", "study of hands": "손 습작", "studies of hands": "손 습작",
    "study for a portrait": "초상 습작", "composition": "구성", "abstraction": "추상", "abstract composition": "추상 구성", "fragment": "조각", "vase": "꽃병", "bowl": "그릇", "cup": "잔",
    "plate": "접시", "jar": "항아리", "bottle": "병", "textile sample": "직물 견본", "textile fragment": "직물 조각", "fragment of a bowl": "그릇 조각", "weight": "추", "ewer": "물병",
}

# ── 단어 사전 (구조 번역용) — 확실한 것만
WORD = {
    "man": "남자", "men": "남자들", "woman": "여인", "women": "여인들", "lady": "귀부인", "gentleman": "신사", "girl": "소녀", "girls": "소녀들", "boy": "소년", "boys": "소년들", "child": "아이", "children": "아이들",
    "mother": "어머니", "father": "아버지", "family": "가족", "old": "늙은", "young": "젊은", "little": "작은", "peasant": "농부", "peasants": "농민들", "shepherd": "목동", "fisherman": "어부", "fishermen": "어부들",
    "soldier": "병사", "soldiers": "병사들", "monk": "수도사", "nun": "수녀", "knight": "기사", "musician": "악사", "musicians": "악사들", "dancer": "무희", "dancers": "무희들", "bather": "목욕하는 사람", "bathers": "목욕하는 사람들",
    "portrait": "초상", "head": "두상", "bust": "흉상", "figure": "인물", "figures": "인물들", "nude": "누드", "study": "습작", "studies": "습작", "sketch": "스케치", "landscape": "풍경", "view": "풍경", "scene": "장면",
    "still": "", "life": "정물", "interior": "실내", "flowers": "꽃", "flower": "꽃", "fruit": "과일", "fruits": "과일", "vase": "꽃병", "basket": "바구니", "table": "탁자", "book": "책", "books": "책",
    "tree": "나무", "trees": "나무들", "forest": "숲", "wood": "숲", "woods": "숲", "river": "강", "lake": "호수", "sea": "바다", "coast": "해안", "beach": "해변", "harbor": "항구", "harbour": "항구", "port": "항구",
    "mountain": "산", "mountains": "산", "hill": "언덕", "hills": "언덕", "valley": "계곡", "field": "들판", "fields": "들판", "meadow": "초원", "garden": "정원", "park": "공원", "road": "길", "path": "오솔길",
    "street": "거리", "village": "마을", "town": "도시", "city": "도시", "house": "집", "houses": "집들", "cottage": "오두막", "farm": "농장", "church": "교회", "castle": "성", "bridge": "다리", "mill": "물방앗간",
    "windmill": "풍차", "boat": "배", "boats": "배들", "ship": "배", "ships": "배들", "sky": "하늘", "clouds": "구름", "sun": "해", "moon": "달", "moonlight": "달빛", "sunset": "해 질 녘", "sunrise": "해돋이",
    "night": "밤", "evening": "저녁", "morning": "아침", "spring": "봄", "summer": "여름", "autumn": "가을", "winter": "겨울", "snow": "눈", "rain": "비", "storm": "폭풍", "wind": "바람", "water": "물",
    "horse": "말", "horses": "말들", "cow": "소", "cows": "소들", "cattle": "소 떼", "sheep": "양", "dog": "개", "dogs": "개들", "cat": "고양이", "bird": "새", "birds": "새들", "fish": "생선", "deer": "사슴",
    "angel": "천사", "angels": "천사들", "saint": "성인", "saints": "성인들", "christ": "그리스도", "virgin": "성모", "madonna": "성모", "god": "신", "gods": "신들", "goddess": "여신",
    "red": "붉은", "blue": "푸른", "green": "초록", "white": "흰", "black": "검은", "yellow": "노란", "golden": "금빛", "two": "두", "three": "세", "four": "네", "five": "다섯",
    "large": "큰", "small": "작은", "great": "큰", "pink": "분홍", "gray": "회색", "grey": "회색", "brown": "갈색", "purple": "보라", "orange": "주황",
    "dress": "드레스", "hat": "모자", "fan": "부채", "parasol": "양산", "umbrella": "우산", "mirror": "거울", "letter": "편지", "guitar": "기타", "violin": "바이올린", "lute": "류트", "skull": "해골", "candle": "촛불",
    "lemons": "레몬", "apples": "사과", "grapes": "포도", "roses": "장미", "lilies": "백합", "tulips": "튤립", "peaches": "복숭아", "oysters": "굴", "wine": "포도주", "bread": "빵",
}
HOLD = {"fan", "parasol", "umbrella", "mirror", "letter", "guitar", "violin", "lute", "skull", "candle", "book", "basket", "flower", "flowers", "hat"}
ART = re.compile(r"^(the|a|an)\s+", re.I)


def _np(s: str) -> str | None:
    """명사구: [관사] [형용사…] 명사 — 모든 단어가 사전에 있을 때만"""
    s = ART.sub("", s.strip().lower())
    if not s:
        return None
    if s in EXACT and " " in s:
        return EXACT[s]
    ws = s.split()
    if ws[:2] == ["still", "life"]:
        rest = " ".join(ws[2:])
        return "정물" if not rest else None
    out = []
    num = False
    for w in ws:
        k = WORD.get(w)
        if k is None:
            return None
        if num and k.endswith("들") and len(k) > 2:
            k = k[:-1]  # '두 소녀들' → '두 소녀'
        num = w in ("two", "three", "four", "five")
        if k:
            out.append(k)
    return " ".join(out) if out else None


def ko_title(title: str) -> str | None:
    if not title:
        return None
    t = re.sub(r"\s*\([^)]*\)\s*$", "", title).strip().rstrip(".").strip()
    key = re.sub(r"\s+", " ", t.lower()).replace("st. ", "saint ").replace("’", "'")
    key2 = ART.sub("", key)
    for k in (key, key2):
        if k in EXACT:
            return EXACT[k]
    # 구조: A with B / A of B / A and B / A in|at|on|by B — 양쪽 모두 사전에 있을 때만
    m = re.match(r"^(.+?) with (.+)$", key2)
    if m:
        a, b = _np(m.group(1)), _np(m.group(2))
        if a and b:
            last = ART.sub("", m.group(2)).split()[-1]
            if m.group(1) in ("still life", "landscape", "interior", "view"):
                return f"{b}{'가' if not _has_batchim(b) else '이'} 있는 {a}"
            return f"{b}{'를' if not _has_batchim(b) else '을'} 든 {a}" if last in HOLD else f"{b}{'와' if not _has_batchim(b) else '과'} 함께 있는 {a}"
    m = re.match(r"^(portrait|head|bust|study|view|figure) of (.+)$", key2)
    if m:
        b = _np(m.group(2))
        if b:
            return f"{b}의 {WORD[m.group(1)]}"
    m = re.match(r"^(.+?) and (.+)$", key2)
    if m and " with " not in key2 and " of " not in key2:
        a, b = _np(m.group(1)), _np(m.group(2))
        if a and b:
            return f"{a}{'와' if not _has_batchim(a) else '과'} {b}"
    m = re.match(r"^(.+?) (?:in|at|on|by|near|under) (?:the )?(.+)$", key2)
    if m:
        a, b = _np(m.group(1)), _np(m.group(2))
        if a and b:
            return f"{b}의 {a}"
    if " " in key2:
        np = _np(key2)
        if np:
            return np
    return None


def _has_batchim(word: str) -> bool:
    ch = word.strip()[-1:] if word else ""
    if not ch or not ("가" <= ch <= "힣"):
        return False
    return (ord(ch) - 0xAC00) % 28 != 0
