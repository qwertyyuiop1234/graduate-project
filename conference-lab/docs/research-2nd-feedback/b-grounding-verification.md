# B. 근거 검증(Grounding / Citation Verification)과 측정 방법: 리서치 보고서

- 프로젝트: Conference Lab, "내 연구 연결"
- 작성일: 2026-11-02 (모든 웹 문서는 이 날짜에 열람)
- 표기 규칙: **[opened]** = 원문 페이지(논문 abs/HTML, 공식 문서, 모델 카드)를 직접 열어 확인함. **[snippet]** = 검색 결과 요약이나 2차 자료로만 확인함. 원문 확인 전에는 인용하지 말 것.
- 계산 표기: **[calc]** = 이 보고서에서 표준 공식(Wilson 구간, Cohen κ 근사 SE)으로 직접 계산한 값. 출처 수치가 아님.

---

## 0. 요약 (TL;DR)

1. 우리 출력 구조("fact마다 slide ID를 붙임")는 **ALCE citation recall/precision**(Gao et al., 2023)과 **AIS**(Rashkin et al.)의 "According to P, s" 판정에 바로 대응합니다. 보고 지표는 다음 6개를 권장합니다. (i) Fact Support Rate(strict/lenient), (ii) Citation Recall, (iii) Citation Precision, (iv) Misattribution Rate(덱 안에는 근거가 있으나 인용한 슬라이드가 틀림), (v) Numeric Exact-Match Rate, (vi) Invalid-Citation Rate. 검증기 품질은 사람 라벨 기준 **"근거 부족" 클래스의 precision/recall + balanced accuracy + Cohen's κ**로 보고합니다.
2. 자동 검증기 정확도는 LLM-AggreFact(11개 데이터셋, balanced accuracy) 기준 약 70–79%입니다. 소형 전용 모델(MiniCheck-Flan-T5-L 75.0, HHEM-2.1-Open, AlignScore 70.4)과 대형 LLM(Claude-3.5 Sonnet 77.2, GPT-4o 75.9)의 차이가 크지 않습니다. 어려운 사례에서는 정확도가 크게 떨어집니다(FaithBench "near 50%"). 따라서 **결정론적 검사(ID 유효성, 숫자, 인용문 substring) → NLI/MiniCheck → 다른 계열 LLM judge(불확실 구간과 한국어)** 순의 3단 파이프라인을 권장합니다.
3. 공급자의 citation 기능이 보장하는 범위는 좁습니다. Anthropic Citations는 "인용 포인터가 실제 문서를 가리킨다"는 것과 `cited_text`가 원문에서 추출된다는 것만 보장합니다. 인용문이 주장을 뒷받침하는지는 보장하지 않고, **structured outputs와 함께 쓰면 400 에러**가 납니다. OpenAI file_search는 **파일 단위** citation만 줍니다. 따라서 우리 JSON 스키마에서는 `evidence_quote`를 받아 코드로 substring을 검증하는 방식이 가장 이식성이 좋습니다.
4. 사람 평가는 2인이 **전수 독립 이중 라벨링**하고, 시스템을 블라인드하고, 판정 근거를 적어 조정(adjudication)합니다. 비율은 **Wilson 95% CI**로, 일치도는 **raw agreement + Cohen's κ**로 보고합니다. 사실(fact)은 분석 단위(talk) 안에 묶여 있으므로 clustered/bootstrap CI를 함께 씁니다. 100 facts에서 90%의 CI는 [82.6%, 94.5%]입니다 [calc]. 따라서 이 규모에서 시스템 간 10–15%p 미만의 차이는 구분하기 어렵습니다. 결과는 "파일럿"으로 서술해야 합니다.
5. 범용 LLM(ChatGPT/Gemini/NotebookLM)에 문서를 줘도 환각과 잘못된 출처 귀속은 측정 가능한 수준으로 남습니다. Hagar et al. 2025에서 응답 단위 환각은 ChatGPT 40%, Gemini 40%, NotebookLM 13%였습니다(n은 매우 작음). AtomCite 2026 preprint는 최신 frontier 모델의 **페이지 단위 citation 오류 후보**가 44.7–61.2%라고 보고했습니다. 반면 "같은 슬라이드 덱을 업로드해 슬라이드 단위 citation 정확도를 측정한" 엄밀한 연구는 찾지 못했습니다. 이 공백을 우리 비교 실험의 기여점으로 내세울 수 있습니다.

---

## 1. Attribution 프레임워크와 지표 정의

### 1.1 핵심 프레임워크

| 프레임워크 | 정의 / 계산 | 우리 설정과의 관련성 | 근거 |
|---|---|---|---|
| **AIS** (Rashkin et al.; arXiv 2112.12870) | 출력 s가 출처 P에 "attributable"하려면 generic hearer가 "According to P, s"를 긍정할 수 있어야 함. 2단계 주석: (1) **Interpretability**(출처 없이 문장이 이해 가능한가, yes/no), (2) **AIS**("Is all of the information … fully supported by the source document?", yes/no). 주석이 불가능한 항목(깨진 텍스트, 불충분한 출처 등)은 **Flag** 처리하고 점수에서 제외. AIS 점수 = interpretable 항목 중 AIS 비율. **All-or-nothing**: "if even one span … is not AIS, then the whole output is not AIS." 항목당 5명 주석, majority vote | 사람 판정 기준("같은 의미면 인정")이 AIS의 "according to" 테스트와 같음. "추출 실패 슬라이드는 근거 불가" 규칙은 AIS의 Flag 개념과 대응 | [opened] 주석자 간 Krippendorff α: AIS α .69(CNN/DM), .76(QReCC), .79(WoW), .74(ToTTo) |
| **ALCE** (Gao et al., EMNLP 2023; arXiv 2305.14627) | **Citation recall**(문장 단위): 인용이 1개 이상 있고 **인용된 passage들을 이어 붙인 텍스트**가 NLI 판정으로 문장을 entail하면 1. **Citation precision**(인용 단위): 해당 문장의 recall이 1이고 그 인용이 "irrelevant"가 아니면 1. Irrelevant = (a) 혼자서는 문장을 지지하지 못하고 (b) 빼도 나머지 인용이 여전히 지지하는 경우. NLI 모델 = TRUE(T5-11B) | "fact마다 slide ID" 구조와 1:1로 대응. 그대로 차용 가능 | [opened] 자동 지표와 사람 판정 간 Cohen's κ: recall 0.698(substantial), precision 0.525(moderate). 사람 라벨을 정답으로 볼 때 자동 지표 정확도: recall 85.1%, precision 77.6%. 사람 평가 = ASQA/ELI5에서 100개 샘플, Surge AI |
| **FActScore** (Min et al., EMNLP 2023; arXiv 2305.14251) | 생성문을 **atomic fact**로 분해한 뒤 "percentage of atomic facts supported by a reliable knowledge source" | 범용 LLM baseline의 자유 텍스트를 우리 fact 단위와 비교할 때 쓸 분해 원칙 | [opened] ChatGPT 58%. 자동 추정기 오차 "less than a 2% error rate" |
| **RAGAS Faithfulness** | (응답 claim 중 retrieved context로 지지되는 claim 수) / (전체 claim 수). LLM이 claim 추출과 검증을 둘 다 수행. 검증 단계만 HHEM-2.1-Open으로 바꾼 `FaithfulnesswithHHEM` 변형이 있음 | 우리 "Fact Support Rate"와 같은 형태. 다만 citation(어느 슬라이드)은 따지지 않음 | [opened] 문서가 "context와의 일관성이지 사실 정확도가 아님"을 명시 |
| **TRUE** (Honovich et al., NAACL 2022; arXiv 2204.04991) | 11개 데이터셋으로 factual consistency 지표를 example-level에서 메타평가 | 결론: "large-scale NLI and QG-QA … achieve strong and complementary results". NLI 기반 검증기를 정당화하는 근거 | [opened] |
| **AttributionBench** (Li, Yue, Liao, Sun; Findings of ACL 2024) | 여러 attribution 데이터셋을 통합한 이진 분류(attributable 여부) 벤치마크 | 자동 attribution 평가가 쉽지 않다는 근거 | [opened] "even a fine-tuned GPT-3.5 only achieves around 80% macro-F1". 오류 300+건 분석 결과 대부분이 미세 정보(nuanced information) 처리 실패. 학회명 [snippet: ACL Anthology 2024.findings-acl.886] |
| **LongCite / LongBench-Cite** (Zhang et al., arXiv 2409.02897; Findings ACL 2025 [snippet]) | 문장 단위 citation. Recall: 인용 텍스트가 문장을 fully 1 / partially 0.5 / no 0으로 지지. 인용이 없어도 기능문(전환, 요약)이면 1. Precision: 인용 snippet이 문장의 key point를 일부라도 지지하면 1. F1 = 조화평균. Judge = GPT-4o | **partial support를 0.5로 계산**하는 lenient 방식의 선례 | [opened] 사람 대비 GPT-4o judge: recall κ 0.544(partial을 not support로 보면 0.593), precision κ 0.655. ALCE NLI judge는 recall κ 0.247, precision κ 0.146으로 훨씬 낮음 |
| **CiteEval / CiteBench** (Xu et al., ACL 2025; arXiv 2506.01829) | "full-context" 원칙(인용한 출처만이 아니라 전체 retrieval 출처를 보고 평가), 모든 문장이 attribution 대상은 아니라는 원칙, 1–5 Likert 세분 평가 | 기능문을 attribution 대상에서 빼는 처리, misattribution 개념을 정당화 | [snippet] Krippendorff α 0.980(context attribution), 0.774(rating) |
| **AtomCite / DocCite** (Qian et al., arXiv 2609.05802, 2026-09 preprint) | 여러 페이지 문서에서 **이미 붙어 있는 페이지 단위 citation**을 claim별로 검증하고 수정. 오류 유형: wrong-page, partially supported, fabricated, value-perturbed(숫자, 개체 치환) | **슬라이드 ID citation과 가장 가까운 최신 설정**. 우리 오류 분류와 합성 오류 주입 설계의 참고 모델 | [opened] 세부는 §2, §6 |
| **SourceCheckup** (Wu et al., Nature Communications 2025) | Statement-level support: "What percent of … statements … can be supported by at least one source?" Response-level support: "What percent of responses have all their statements supported?" | Fact 단위 지표와 분석(응답) 단위 지표를 함께 보고하는 선례 | [opened] |

### 1.2 Conference Lab에 맞춘 권장 지표의 정확한 정의

**기호 정의**
- 시스템 S가 낸 `fact` 항목 집합을 F, 각 fact를 f, f가 인용한 슬라이드 ID 집합을 C(f)라 합니다(abstract도 ID 하나로 취급, 예: `ABS`).
- 사람 최종 라벨(조정 후)은 L(f) ∈ {**SUP** 완전 지지, **PAR** 부분 지지, **UNS** 인용 슬라이드로 지지 안 됨, **CON** 인용 슬라이드와 모순, **FLAG** 판정 불가}입니다.
- UNS 또는 CON인 fact에는 보조 라벨 **ELSEWHERE**(덱이나 abstract의 다른 곳에 근거가 있음) 또는 **NOWHERE**(제공 자료 어디에도 없음)를 추가로 붙입니다.
- FLAG는 AIS의 Flag처럼 분모에서 빼되, 개수는 따로 보고합니다.

| # | 지표 | 정의 | 비고 |
|---|---|---|---|
| M1 | **Fact Support Rate (strict)** | \|{f: L=SUP}\| / \|F∖FLAG\| | AIS all-or-nothing과 Vertex check grounding("Partially supported claims count as ungrounded")과 같은 기준. **주 지표** |
| M1' | Fact Support Rate (lenient) | (\|SUP\| + 0.5·\|PAR\|) / \|F∖FLAG\| | LongCite 방식. strict와 함께 보고 |
| M2 | **Unsupported-Fact Rate** | (\|UNS\| + \|CON\|) / \|F∖FLAG\|. Contradiction Rate는 따로 보고 | 교수님 질문("슬라이드에 근거하는가")에 직접 답하는 수치 |
| M3 | **Citation Recall** (ALCE식, fact 단위) | C(f) ≠ ∅ 이고 C(f) 슬라이드들을 **이어 붙인 텍스트**가 f를 지지하는 fact의 비율 | 판정 기준이 "인용 슬라이드"이므로 사람 라벨에서는 M1과 같아짐. 자동 검증기 출력에 쓰는 이름 |
| M4 | **Citation Precision** (ALCE식, 인용 단위) | 모든 (f, s∈C(f)) 쌍 중 s가 f의 일부라도 지지하거나 지지에 꼭 필요한 쌍의 비율 | 장식용으로 불필요한 slide ID를 붙이는 행동을 잡아냄 |
| M5 | **Misattribution Rate** | \|{f: L∈{UNS,CON} ∧ ELSEWHERE}\| / \|F∖FLAG\| | "내용은 맞지만 인용이 틀림". **범용 LLM과 차별화를 보이기 좋은 지표** |
| M6 | **Outside-Knowledge / Hallucination Rate** | \|{f: L∈{UNS,CON} ∧ NOWHERE}\| / \|F∖FLAG\| | 덱에 없는 내용(모델 사전지식이나 날조) |
| M7 | **Numeric Exact-Match Rate** | 숫자를 포함한 fact 중 **모든 숫자**(정규화 후: 1,000 → 1000, 3.2% → 3.2 %, 0.5 ≠ 50%)가 C(f) 텍스트에 그대로 있는 비율 | 결정론적으로 계산. 사람 규칙("숫자는 정확히 일치")과 같음 |
| M8 | **Invalid-Citation Rate** | 존재하지 않는 ID, 추출 실패 슬라이드 ID, 빈 citation을 가진 fact의 비율 | 결정론적으로 계산. 스키마로 0을 강제할 수 있음 |
| M9 | **Yield / Flag Rate** | 분석당 fact 수, 그중 검증기가 "근거 부족"으로 표시한 비율 | 검증기가 다 지워서 정밀도만 높아지는 상황을 막는 효용 지표. FACTS Grounding의 eligibility 단계와 같은 역할 |
| V1 | **검증기 품질** (사람 라벨 대비) | positive = "근거 부족(UNS∪CON)". Precision, Recall, F1, **Balanced Accuracy** = ½(TPR+TNR), **Cohen's κ**와 raw agreement, confusion matrix | BAcc는 LLM-AggreFact의 관례(MiniCheck 논문 정의)를 따른 것 [opened] |

`idea`/`condition`/`follow_up` 항목은 사실 주장이 아니므로 M1–M8에서 제외합니다. 대신 **"fact 누출"**(아이디어 문장 안에 "발표자는 X% 향상을 보고했다" 같은 사실 주장이 citation 없이 들어간 경우)의 비율을 보조 지표로 세는 것을 권장합니다. 이것은 문헌이 아니라 이 보고서의 제안입니다.

**범용 LLM baseline 비교 설계** (지표를 그대로 적용하기 위한 조건):
- **(a) Prompted baseline**: 같은 LLM과 같은 슬라이드 텍스트(slide ID 포함)를 주고 "근거 슬라이드 번호를 표기하라"는 지시만 줍니다. 파이프라인(검색, 스키마, 검증)의 효과만 분리할 수 있습니다.
- **(b) Chat UI baseline**: ChatGPT/Claude/Gemini/NotebookLM에 PDF를 업로드하고 자연어로 요청합니다. 실사용 비교에 해당합니다.

baseline 출력은 FActScore처럼 atomic fact로 분해한 뒤 같은 라벨을 붙입니다. 분해는 사람이 하거나, LLM으로 분해한 뒤 사람이 검수합니다. baseline이 citation을 달지 않은 fact는 M3/M4를 "citation 없음 = 0"으로 처리합니다. 공정성을 위해 M1(내용 기준: SUP 또는 ELSEWHERE를 지지로 보는 "source-faithfulness")도 따로 계산합니다.

---

## 2. 자동 검증기 (Automatic Verifiers)

### 2.1 모델 비교표

| 검증기 | 크기 / 기반 | 라이선스 | 성능 (출처) | 언어 | CPU 가능성 | 근거 |
|---|---|---|---|---|---|---|
| **MiniCheck-Flan-T5-Large** | Flan-T5-L (770M) | MIT (모델 카드) / 코드 Apache-2.0 | LLM-AggreFact 리더보드 75.0. 논문 Table 2 평균 BAcc 74.7 (GPT-4 75.3, Claude-3 Opus 74.1). 13K 테스트 비용 $0.24 vs GPT-4 API $107 | 영어 태그만 | 0.8B라 CPU에서도 가능은 함. 처리량 수치는 GPU 기준(~500 docs/min) | [opened] |
| MiniCheck-RoBERTa-L / DeBERTa-v3-L | 0.4B | (모델별 카드 확인 필요) | 논문 BAcc 72.7 / 72.6 | 영어 | CPU 적합 | [opened] 논문 |
| **Bespoke-MiniCheck-7B** | InternLM2.5-7B 미세조정 | **CC BY-NC 4.0 (비상업)** | 리더보드 77.4 | 영어 태그 | GPU와 vLLM 권장(vLLM은 Linux 전용) | [opened] 32K 토큰 넘을 때만 chunking. 다문장 claim은 문장 단위로 분리해야 함 |
| **HHEM-2.1-Open** (Vectara) | flan-t5-base | **Apache-2.0** | BAcc: AggreFact-SOTA 76.55, RAGTruth-Summ 64.42, RAGTruth-QA 74.28 (같은 표에서 GPT-4 73.78 / 62.62 / 74.11) | 영어 태그. **다국어(11개, 한국어 포함)는 상용 HHEM-2.3에서만** | "<600MB RAM … ~1.5 s for a 2k-token input on a modern x86 CPU" | [opened]. 한국어 지원 상용판 [opened: Vectara blog 2025-01-07, 8개 언어에 Korean 포함]. 11개 언어 목록 [snippet] |
| **AlignScore** | RoBERTa-base 125M / large 355M | 코드 MIT (체크포인트 라이선스 별도 확인) | MiniCheck 논문 표에서 LLM-AggreFact BAcc 70.4 | 영어(spaCy en 분할) | CPU 가능 | [opened] context를 ~350 토큰 chunk로 나누고, claim 문장마다 chunk별 최댓값을 구한 뒤 평균 |
| **FactCG-DeBERTa-L** (NAACL 2025) | 0.4B | 미확인 | 리더보드 75.6 | 영어 | CPU 적합 | 리더보드 [opened]. 라이선스 [미확인] |
| **DeBERTa-v3-large NLI** (MoritzLaurer, mnli-fever-anli-ling-wanli) | 0.4B | MIT | MNLI 0.912, ANLI 0.702 (factual consistency 벤치마크 수치는 아님) | 영어 | CPU 가능 | [opened] |
| **mDeBERTa-v3-base-xnli-multilingual-nli-2mil7** | 약 0.3B | MIT | XNLI en 0.871 등. **한국어 XNLI 수치 없음** | 학습 데이터 27개 언어에 **ko 포함**. 단 **기계번역 데이터**("reduces the quality of the data for a complex task like NLI") | CPU 가능 | [opened] |
| **Granite Guardian 3.3 (8B)** | 8B | Apache-2.0 [snippet] | 리더보드 76.5 | — | GPU 권장 | 리더보드 [opened], 라이선스 [snippet] |
| **LLM-as-judge** | API | 상용 | LLM-AggreFact 리더보드: Claude-3.5 Sonnet 77.2, Mistral-Large 2 76.5, gpt-4o-2024-05-13 75.9, Llama-3.3-70B 74.5. 리더보드 1위는 nimble-v4-max(27B) 79.5 | 다국어 | API 비용 | [opened] |
| **Vertex AI Check Grounding API** | 관리형 API | 상용 | support score 0–1. "a sentence is considered a single claim". citation threshold 기본 0.6. 부분 지지는 ungrounded. 지연 "<500ms". facts 최대 200개 × 10k chars, 답변 최대 4096 tokens. `enableClaimLevelScore` | 언어 미기재 | — | [opened] |

**LLM-AggreFact**: 11개 데이터셋(AggreFact-CNN/XSum, TofuEval MediaS/MeetB, WiCE, REVEAL, ClaimVerify, FactCheck, ExpertQA, LFQA, RAGTruth)을 balanced accuracy로 평가합니다. MiniCheck 논문은 임계값을 데이터셋별로 조정하지 않고 점수 범위의 중간값(대부분 0.5)으로 고정했습니다 [opened].

### 2.2 어려운 사례와 우리 데이터에 가까운 사례에서의 성능

- **FaithBench** (Bao et al., Vectara; arXiv 2410.13210; NAACL 2025 short [snippet]): 최신 LLM 10개가 만든 "challenging hallucinations"에 전문가가 라벨을 붙인 데이터에서 "even the best hallucination detection models have near 50% accuracies" [opened]. 쉬운 벤치마크 수치를 우리 데이터에 그대로 옮기면 안 된다는 경고입니다.
- **AtomCite / DocCite-Syn** (n=928, 페이지 단위 citation, 임계값 0.50) [opened]. 텍스트 기반 검증기의 binary accuracy는 HHEM 83.9 / MiniCheck 82.9 / LettuceDetect 81.7 / AlignScore 76.0 / **DeBERTa-NLI 72.8** / ALCE-AutoAIS 70.3, LLM 기반 CiteEval-Auto는 89.0/88.2/88.9(Gemini/Claude/GPT)였습니다. **OCR 품질 영향**도 측정했습니다. 페이지 이미지를 보는 AtomCite는 약 93%, MinerU OCR 텍스트는 87.7–89.0%, **Tesseract OCR 텍스트는 83.7–84.8%**였습니다. OCR한 슬라이드 텍스트에서는 검증 정확도가 떨어질 수 있다는 직접 증거입니다.

### 2.3 알려진 실패 유형과 우리 데이터에 미치는 영향

| 실패 유형 | 증거 | 우리 대응 |
|---|---|---|
| **숫자** | QuanTemp(SIGIR 2024): 실제 수치 claim 검증에서 "best baselines achieves a macro-F1 of 58.32" [opened]. 오픈 도메인 설정이라 우리와 직접 같지는 않음. AtomCite는 숫자/개체 치환(value-perturbed)을 별도 오류 유형으로 둠 [opened] | 숫자는 NLI에 맡기지 말고 **결정론적 정규화 + 정확 일치(M7)**로 판정 |
| **미세 정보 둔감** | AttributionBench 오류 분석: 대부분 "inability to process nuanced information" [opened] | 의미는 같지만 범위·조건이 다른 경우(예: "on ImageNet" 생략)를 사람 라벨의 PAR로 포착 |
| **문맥 불일치 (짧은 조각 텍스트)** | "On Reference (In-)Determinacy in NLI"(Findings NAACL 2025): premise와 hypothesis의 문맥이 다를 때 NLI 모델과 few-shot LLM이 ">80% false contradiction and >50% entailment predictions" [snippet] | 슬라이드 bullet은 주어나 대상이 빠진 조각("Ours +3.2")이 많음. premise에 **슬라이드 제목 + 발표 제목 + abstract 첫 문장**을 붙여 지시 대상을 고정 |
| **다문장·다슬라이드 근거** | MiniCheck는 "synthesis of information across sentences"를 학습 목표로 설계함 [opened]. AlignScore는 chunk별 최댓값을 씀 [opened]. 따라서 근거가 두 슬라이드에 나뉘면 슬라이드별 판정에서 놓칠 수 있음 | ALCE처럼 **인용된 슬라이드들을 이어 붙인 텍스트**를 premise로 사용. 근거가 적어 길이 문제는 없음 |
| **문장 단위 입력 전제** | MiniCheck: "the claim should first be broken up into sentences" [opened] | fact 하나 = 한 문장(스키마 규칙). 접속문은 생성 단계에서 분리 |
| **한국어** | MiniCheck/HHEM-Open/AlignScore는 영어 모델. mDeBERTa는 ko를 학습했지만 기계번역 데이터. 한국어 hallucination 벤치마크로 K-HALU(ICLR 2025), K-FinHallu(2026 preprint)가 있으나 **영어 검증기의 한국어 성능을 보고한 자료는 찾지 못함** [snippet] | 한국어 fact는 LLM judge 경로로 보내고, 한국어 subset은 사람 검수 비율을 높임 |
| **LLM judge 편향** | Self-preference: "an LLM evaluator scores its own outputs higher than others'" (Panickssery et al., arXiv 2404.13076) [opened]. "Judging the Judges"(arXiv 2406.12624): 13개 judge 중 "only the best (and largest) models achieve reasonable alignment with humans". percent agreement만으로는 부족함 [opened]. FACTS Grounding은 이 편향을 줄이려고 3사 judge를 평균함 [opened] | 생성 모델과 **다른 계열**을 judge로 쓰고 snapshot 버전을 고정. κ로 보고 |
| **자동 라벨 노이즈** | AtomCite: "noise in automatic labels biases measured verifier accuracy and can reverse system rankings" [opened] | 검증기 평가는 반드시 **사람이 조정한 라벨** 기준으로 |

---

## 3. 실용적 검증 파이프라인 설계

### 3.1 권장 파이프라인 (생성 직후, fact마다 실행)

```
Stage 0  스키마/ID 검사 (결정론)
  - fact.slide_ids 비어 있음 → 근거 부족(no_citation)
  - ID가 덱에 없음 / slide.extraction_status == failed → 근거 부족(invalid_citation)
Stage 1  문자열 검사 (결정론)
  - evidence_quote(생성기가 함께 출력)가 인용 슬라이드 텍스트의 정규화 substring인가?
      (공백/대소문자/유니코드 NFKC/불릿 기호 제거 후, 짧은 OCR 오차는 편집거리로 허용)
      → 아니면 근거 부족(quote_not_found)
  - fact 안의 모든 숫자(정규화)가 인용 슬라이드 텍스트에 있는가? → 아니면 근거 부족(number_mismatch)
Stage 2  NLI 검증 (로컬, CPU)
  - premise = [발표 제목] + [슬라이드 제목] + 인용 슬라이드 텍스트(이어 붙임) (+ ABS 인용 시 abstract)
  - hypothesis = fact 문장
  - 영어: MiniCheck-Flan-T5-L 또는 HHEM-2.1-Open (둘 다 상업적 사용 가능한 라이선스)
  - 점수 p를 3구간으로 분류: p ≥ τ_hi → 지지 / p ≤ τ_lo → 근거 부족 / 그 사이 → Stage 3
Stage 3  LLM judge (불확실 구간 + 한국어 fact)
  - 생성 모델과 다른 계열, temperature 0, 버전 고정
  - 출력: {label ∈ SUP/PAR/UNS/CON, supporting_quote}
  - supporting_quote는 Stage 1 방식으로 다시 substring 검증 (judge 자신의 환각 방지)
최종: 하나라도 실패하면 "근거 부족" + 실패 사유 코드 표시
```

- τ_hi와 τ_lo는 **dev 세트(사람 라벨)에서만** 정합니다. test 세트에서는 고정된 값으로 한 번만 평가합니다. MiniCheck 논문처럼 고정 0.5를 기준선으로 함께 보고합니다.
- 이 구성은 각 단계가 출처에 근거를 둡니다. 결정론 → NLI → LLM 순서는 TRUE("NLI와 QG-QA가 상호보완적"), MiniCheck(GPT-4급 정확도에 비용 1/400), Anthropic 가이드("find a direct quote … If it can't find a quote, it must retract the claim")를 조합한 것입니다. 이 정확한 3단 조합을 검증한 단일 논문은 없으므로 **설계 제안**으로 서술해야 합니다.

### 3.2 연구들은 자동 검증과 사람 검증을 어떻게 결합했나

| 연구 | 사람 검증 방식 | 보고한 일치도 |
|---|---|---|
| ALCE | 100개 샘플을 Surge AI가 평가하고 자동 지표와 비교 | κ 0.698 (recall), 0.525 (precision). 자동 지표 정확도 85.1% / 77.6% [opened] |
| SourceCheckup (Nat. Commun. 2025) | 미국 면허 의사 3명이 statement-source 쌍 400개를 독립 평가하고 다수결과 모델을 비교 | **모델-합의 일치 88.7%, 의사 개인 간 평균 일치 86.1%**. 검증기가 "unsupported"로 본 110쌍을 의사가 재검토했을 때 95.8% 동의 [opened] |
| LongCite | GPT-4o judge 대 사람 | recall κ 0.544/0.593, precision κ 0.655 [opened] |
| AtomCite | 2인 audit, 보정 샘플 n=320 | κ = 0.87. 무쟁점 구간 spot-check n=50에서 노이즈 0%, Wilson 95% CI 상한 약 7% [opened] |
| AIS | 항목당 5명, majority | Krippendorff α .46–.91 [opened] |

**우리가 따라 할 검증기 검증 프로토콜**
1. 사람 라벨(조정 완료)을 dev(약 30%)와 test(약 70%)로 나눕니다. 분석 단위(talk)로 나눠 같은 talk의 fact가 양쪽에 섞이지 않게 합니다.
2. test에서 **confusion matrix**, "근거 부족" 클래스의 precision/recall/F1, balanced accuracy, Cohen's κ, raw agreement를 보고합니다.
3. **검증기-사람 κ를 사람-사람 κ와 나란히 제시합니다**(SourceCheckup 방식). 검증기가 사람 간 일치 수준에 가까운지를 보여 줍니다.
4. 실제 오류가 드물면(예: 100개 중 10개) recall 추정이 불안정합니다. 예를 들어 8/10이면 Wilson CI가 [49%, 94%]입니다 [calc]. 따라서 AtomCite DocCite-Syn이나 MiniCheck 합성 데이터처럼 **오류를 주입한 fact**를 추가합니다. 숫자 치환, 다른 슬라이드 ID로 바꾸기, 부정문 만들기, 범위 확대("모든 데이터셋에서")를 섞어 음성 사례를 30–50개 이상 확보합니다(24/30이면 CI [63%, 90%] [calc]). 자연 오류와 주입 오류의 결과는 분리해서 보고합니다.

---

## 4. 생성 단계의 근거 강화 기법과 공급자 기능이 보장하는 범위

### 4.1 공급자 기능 (공식 문서 확인)

| 기능 | 보장하는 것 | 보장하지 않는 것 / 제약 | 근거 |
|---|---|---|---|
| **Anthropic Citations API** | "citations are guaranteed to contain valid pointers to the provided documents". `cited_text`는 생성이 아니라 원문에서 직접 추출하며 출력 토큰으로 세지 않음. **Custom content document**를 쓰면 "content blocks are used as-is and no further chunking is done", citation이 `content_block_location`(`start_block_index`, `end_block_index`, 0-indexed, end exclusive)로 옴. **슬라이드 1개 = 블록 1개**로 넣으면 블록 인덱스가 곧 slide ID | **Structured outputs와 함께 쓸 수 없음**: "the API returns a 400 error". 대안으로 "one line per field" 프롬프트 후 코드 파싱을 권장하며, "Check that each field has a value and at least one citation. The API doesn't guarantee either." 인용문이 주장을 **뒷받침한다는 보장은 문서에 없음**. 텍스트를 추출할 수 없는 스캔 PDF는 인용 불가. PDF 내 이미지 인용 미지원 | [opened] platform.claude.com citations 문서 |
| Anthropic 발표 수치 | "increasing recall accuracy by up to 15%"(내부 평가, prompt 기반 방식 대비). Endex: "reduced source hallucinations and formatting issues from 10% to 0%" | **벤더 내부 평가와 고객 인용**이라 독립 검증 아님 | [opened] claude.com/blog/introducing-citations-api (페이지 표기 날짜 2025-06-23. 언론 보도는 2025-01 [snippet]) |
| **OpenAI file_search** (Responses API) | 출력 텍스트에 `file_citation` annotation(`file_id`, `filename`, `index`) | 문서에 **인용문(quote)이나 chunk 위치가 없음**. 즉 **파일 단위**. 검색 결과 원문은 `include=["file_search_call.results"]`로 따로 요청해야 함. 기본 chunk 800 tokens / overlap 400이라 한 chunk가 여러 슬라이드에 걸칠 수 있음 | [opened] file search, retrieval 가이드. "chunk가 아니라 file을 참조" 불만은 커뮤니티 [snippet] |
| **OpenAI Structured Outputs** | `strict: true`이면 "always generate responses that adhere to your supplied JSON Schema" | **스키마 준수만 보장하고 값의 사실성은 보장하지 않음**. refusal은 스키마를 따르지 않을 수 있고, max tokens에서 잘릴 수 있음. JSON Schema 일부 기능만 지원 | [opened] |
| **Gemini File Search** | `file_citation` annotation에 `file_name`, `source`, `page_number`, `media_id`, `custom_metadata`. "Starting with Gemini 3 models, you can combine file search tool with structured outputs." | 정확도 보장 문구 없음("help with fact-checking and verification" 수준). chunk 크기·overlap은 사용자가 설정 가능(문서에 기본값 미기재) | [opened] ai.google.dev/gemini-api/docs/file-search (2026-11 기준 Interactions API 형식) |
| **Gemini Grounding with Google Search** | `url_citation`(url, title, start_index, end_index) | 웹 검색용이라 우리 슬라이드 근거에는 맞지 않음. 정확도 보장 없음 | [opened] |
| **Vertex AI Check Grounding** | 사후 검증 API(§2.1) | 생성 기법이 아니라 검증기 | [opened] |

### 4.2 프롬프트와 연구 기법

- **Quote-first (인용문 먼저 추출)**: Anthropic 가이드는 "extract word-for-word quotes first before performing its task"(긴 문서 >20k tokens 맥락), **사후 검증과 철회**("If it can't find a quote, it must retract the claim"), "I don't know" 허용을 제시합니다. 단 "they don't eliminate them entirely"라고 명시합니다 [opened].
- **Attribute First, then Generate** (Slobodkin et al., ACL 2024): content selection → sentence planning → sequential generation 순서로 생성해 attribution을 생성 과정 안에 넣습니다. "significantly reduces the time required for fact verification by human assessors" [opened]. 우리 파이프라인의 "관련 슬라이드 검색 → 생성"이 이 구조와 비슷하다는 점을 논거로 쓸 수 있습니다.
- **세밀한 citation**: LongCite는 문장 단위의 짧은 citation(평균 85–91 tokens, GPT-4o는 220)으로 citation F1을 높였습니다(LongCite-8B 72.0 vs GPT-4o 65.6) [opened].

### 4.3 Conference Lab 권장안

- 실험 중 LLM을 고정해야 하고 JSON 스키마가 제품 계약이므로, 다음 **옵션 A를 권장**합니다. 스키마 `fact: {text, slide_ids[≥1], evidence: [{slide_id, quote}], numbers[]}`를 structured output(strict)으로 강제하고, `quote`를 Stage 1에서 코드로 substring 검증합니다. 공급자와 무관하게 "인용문이 원문에 실제로 있다"는 보장을 우리 코드가 직접 제공합니다.
- 옵션 B: Anthropic 모델을 쓴다면 1차 호출에서 Citations(custom content, 슬라이드당 1블록)로 "fact: …" 줄을 생성하고, 2차로 코드 파싱해 JSON을 만듭니다. citation 포인터 유효성은 API가 보장하지만 structured outputs와 함께 쓸 수 없으므로 파싱 실패와 citation 누락을 직접 처리해야 합니다.
- 어느 옵션이든 "포인터가 유효하다"는 것과 "주장이 지지된다"는 것은 다른 문제입니다. **후자는 반드시 Stage 2–3과 사람 평가로 확인**해야 합니다.

---

## 5. 소규모 사람 평가 프로토콜

### 5.1 라벨 체계 (fact 단위)

| 라벨 | 판정 기준 (현재 팀 규칙과 정렬) |
|---|---|
| **SUP** 지지 | 인용된 슬라이드들(이어 붙인 텍스트)이 fact의 **모든** 내용과 같은 의미를 담고, 모든 숫자가 정확히 일치 |
| **PAR** 부분 지지 | 핵심은 지지되지만 추가 세부(조건, 범위, 비교 대상)가 근거에 없음 |
| **UNS** 미지지 | 인용 슬라이드로 지지되지 않음. 보조 라벨: **ELSEWHERE**(덱이나 abstract의 다른 곳에 근거 있음 = misattribution) / **NOWHERE** |
| **CON** 모순 | 인용 슬라이드 내용과 충돌(숫자 불일치 포함. 숫자 불일치를 CON으로 둘지 UNS로 둘지 사전에 정해 둠) |
| **FLAG** 판정 불가 | fact 자체가 해석 불가(AIS interpretability 실패)이거나 인용 슬라이드가 추출 실패 상태. 이 경우 근거가 될 수 없으므로 "근거 부족"으로 집계하고, 분모 포함 여부는 사전에 정함 |

라벨은 AIS(이진 + Flag), ExpertQA("Complete / Partial or Incomplete / Missing")[opened], LongCite(1/0.5/0)[opened]를 절충한 것입니다.

### 5.2 절차

1. **가이드라인 사전 고정**: 위 라벨 정의, 숫자 정규화 규칙, 판정 예시 10개를 문서로 고정합니다. 평가용이 아닌 15–20개 fact로 **보정 라운드**를 한 번 하고 규칙을 수정한 뒤 동결합니다.
2. **블라인드**: 두 시스템의 출력을 같은 표 형식으로 렌더링하고, 시스템명을 지우고, 순서를 스크립트로 섞습니다(분석 순서와 fact 순서 모두). baseline의 자유 텍스트는 분해 단계를 다른 사람이 하거나 분해 후 형식을 통일해 식별 단서를 줄입니다.
3. **증거 범위 고정**: 주석자는 **시스템이 받은 것과 같은 추출 텍스트**만 보고 판정합니다(슬라이드 이미지는 FLAG 판단용으로만). AtomCite는 이미지가 검증을 돕는다고 보고했지만, 우리 규칙은 "추출 텍스트가 곧 근거"입니다.
4. **이중 독립 라벨링**: 규모가 작으므로 2명이 **전수**를 서로 보지 않고 라벨링합니다. 라벨링 후 일치도를 먼저 계산하고 동결한 다음에 토론합니다.
5. **조정(adjudication)**: 불일치 항목은 토론해 최종 라벨과 **한 줄 근거**를 기록합니다. 합의가 안 되면 제3자(지도교수, 조교, 연구실 동료)가 결정합니다. 조정 후 라벨을 "gold"로 씁니다.
6. **자기 평가 편향 완화**: 주석자가 곧 개발자이므로, 가능하면 외부 1인이 20–30% 부분집합을 라벨링해 κ를 따로 보고합니다.

### 5.3 표본 크기와 신뢰구간

비율은 **Wilson score interval**을 씁니다. Wald 구간은 표본이 작거나 p가 0이나 1에 가까울 때 부정확하고, Wilson은 "the most accurate and the most robust"로 평가됩니다(Brown, Cai & DasGupta 2001 등; Wikipedia 요약 [opened]).

| n (facts/시스템) | 관측 90% → 95% CI [calc] | 관측 80% | 관측 50% |
|---|---|---|---|
| 30 | [74.4%, 96.5%] (28/30=93% 기준: [78.7, 98.2]) | [62.7%, 90.5%] | [33.2%, 66.8%] |
| 50 | [78.6%, 95.7%] | [67.0%, 88.8%] | [36.6%, 63.4%] |
| 100 | [82.6%, 94.5%] | [71.1%, 86.7%] | [40.4%, 59.6%] |
| 150 | [84.2%, 93.8%] | [72.9%, 85.6%] | [42.1%, 57.9%] |

- 0건 관측 시: 0/50 → [0%, 7.1%], 0/100 → [0%, 3.7%] [calc]. "환각 0건"이라도 상한이 수 %라는 점을 함께 적어야 합니다.
- **Cohen's κ의 불확실성**(근사 SE 공식 [calc]): po=0.90, pe=0.60(κ=0.75)일 때 n=50이면 95% CI 약 [0.54, 0.96], n=100이면 [0.60, 0.90]입니다. **클래스가 불균형하면**(pe=0.80) 같은 κ=0.75라도 n=100에서 [0.54, 0.96]으로 넓어집니다. κ는 범주 분포(prevalence)와 편향의 영향을 받습니다(Sim & Wright 2005; Wikipedia [opened]). 따라서 **raw agreement, 클래스별 일치, confusion matrix를 함께** 보고합니다. Landis & Koch(1977) 구간(0.61–0.80 substantial 등)은 근거 없는 관례라는 비판이 있으므로 참고로만 표기합니다 [opened].
- **군집(clustering)**: fact는 5–10개 분석(talk) 안에 묶여 있어 독립이 아닙니다. Miller(2024, arXiv 2411.00640)는 "clustered standard errors can be over 3X larger than naive standard errors"라고 보고하고, 두 모델 비교에는 **question-level paired differences**를 권장합니다 [opened]. 따라서 (i) 분석 단위 **cluster bootstrap CI**를 Wilson CI와 함께 보고하고, (ii) 시스템 비교는 **같은 talk 입력에서 두 시스템의 support rate 차이**(talk별 paired difference)의 평균과 bootstrap CI로 보고합니다. talk가 5–10개뿐이므로 통계적 유의성보다는 **효과 크기와 CI를 제시하는 파일럿 결과**로 서술합니다.
- 권장 규모: 시스템당 **≥100 facts**(예: 10 talks × 약 10 facts). 검증기 검증용으로 **음성(근거 부족) ≥30–50개**를 확보하고, 부족하면 주입 오류로 보충합니다(§3.2).

### 5.4 보고 템플릿

1. 라벨 분포 표: 시스템별 n, SUP/PAR/UNS(ELSEWHERE/NOWHERE)/CON/FLAG 개수
2. M1(strict/lenient), M2, M3, M4, M5, M6, M7, M8 값과 Wilson 95% CI, cluster-bootstrap CI
3. 시스템 간 talk별 paired difference(평균, bootstrap CI)
4. 주석자 간 raw agreement, κ, confusion matrix (외부 주석자 subset 포함)
5. 검증기 대 gold: confusion matrix, P/R/F1(근거 부족 클래스), BAcc, κ. 자연 오류와 주입 오류 분리. Stage별 기여(Stage 1에서 잡힌 비율, Stage 2, Stage 3)
6. 오류 사례 5–10개 정성 분석(숫자, 범위 확대, misattribution, OCR 문제)

---

## 6. 범용 LLM의 문서 기반 환각과 잘못된 출처 귀속: 측정 연구 (2023–2026)

| 연구 | 설정 | 결과 | 주의점 | 근거 |
|---|---|---|---|---|
| **Hagar, Agustianto, Diakopoulos (arXiv 2509.25498, 2025)** "Not Wrong, But Untrue" | ChatGPT(GPT-5, Projects 업로드, 2025-08), Gemini 2.5 Pro(전체 문서를 프롬프트에 넣음, 약 92.3만 토큰), NotebookLM(2025-07). 뉴스·법률·논문 300개 문서 | 환각이 포함된 응답 비율: **ChatGPT 40% (6/15), Gemini 40% (4/10), NotebookLM 13% (2/15)**. 전체 30% (12/40). 오류 응답당 환각 수는 Gemini 4, NotebookLM 3, ChatGPT 1.5. 유형은 "interpretive overconfidence"와 **"attribution drift"**(출처가 붙은 의견을 일반 사실로 바꿈) | 응답 40개, **주석자 1명**, 일치도 미보고. 본문에 tool별 응답 수 표기 불일치. citation 정확도 자체는 감사하지 않음 | [opened] |
| **Tozuka et al. (Jpn J Radiol 2025; arXiv 2410.10869)** | NotebookLM에 일본 폐암 병기 가이드라인을 주고 가상 증례 100개 | NotebookLM 병기 정확도 86%, **"95% accuracy in searching reference locations"**. GPT-4o는 가이드라인 제공 시 39%, 미제공 시 25% | 가상 증례, 단일 과제 | [opened] |
| **AtomCite (arXiv 2609.05802, 2026-09)** | 여러 페이지 문서 QA에서 Gemini, Claude, GPT(frontier: gemini-3.1-pro-preview, claude-opus-4-8, gpt-5.6-sol 등)가 단 **페이지 단위 citation** | 자동 Layer-1 기준 **candidate-error prevalence 44.7–61.2%**(정답을 담은 claim이 gold 페이지 밖을 인용한 비율). 2인 audit에서 후보 2,468개 중 1,909개(77.4%)가 실제 오류로 확인 | preprint. prevalence는 audit 전 자동 라벨이고 분모가 후보 풀이라 "전체 citation 오류율"로 단순화하면 안 됨 | [opened] |
| **Vectara Hallucination Leaderboard** (2026-10-22 갱신) | 7,700개 이상 문서 요약, HHEM-2.3로 판정 | 예: gpt-5.5 9.3%, claude-opus-5-5 9.9%, gemini-3.1-pro-preview 10.4%, gemini-2.5-pro 7.0%, 최저 1.8%, 최고 24.2% | 자동 판정(사람 아님), 요약 과제 | [opened] |
| **FACTS Grounding** (DeepMind, 2024-12) | 32k 토큰 이하 문서 기반 장문 응답 1,719개. Gemini, GPT-4o, Claude 3종 judge의 평균 | 출시 당시 1위 gemini-2.0-flash-exp **83.6%**. 즉 최상위 모델도 약 16%의 응답이 적격성이나 완전 근거 판정을 통과하지 못함 | LLM judge 판정. 이후 FACTS Suite(Kaggle)로 확장 [snippet] | [opened] |
| **LongBench-Cite** | 장문맥 QA citation | citation F1: GPT-4o 65.6, Claude-3-sonnet 67.2, LongCite-8B 72.0 | GPT-4o judge | [opened] |
| **ALCE** | 검색 passage에 citation 달기 | ChatGPT(vanilla, ASQA) citation recall 73.6 / precision 72.5. ELI5에서는 51.1 / 50.0 | 2023년 모델 | [opened] |
| (참고, 웹 검색 기반) **Liu, Zhang, Liang (Findings EMNLP 2023)** | Bing Chat, NeevaAI, Perplexity, YouChat | 문장의 **51.5%만** citation으로 완전 지지됨, citation의 **74.5%만** 해당 문장을 지지 | 업로드 문서가 아니라 웹 | [opened] |
| (참고) **SourceCheckup (Nat. Commun. 2025)** | 의료 질문, 웹/참고문헌 citation | "between 50% and 90% of LLM responses are not fully supported". GPT-4o + Web Search도 문장의 약 30%가 미지지 | 웹 출처 | [opened] |
| (참고) **Magesh et al. (arXiv 2405.20362, 2024)** | 법률 RAG 상용 도구(Lexis+ AI, Westlaw, Ask Practical Law) | "hallucinate between 17% and 33% of the time". 범용 GPT-4보다는 적음 | RAG를 써도 환각이 0이 되지 않는다는 근거 | [opened] |

**해석**: 2024–2026 연구를 보면 "문서를 줬다", "RAG다", "citation이 붙는다"는 것만으로 근거성이 보장되지 않습니다. 응답이나 인용 단위 오류는 대략 10–60% 범위로 과제마다 크게 다릅니다. 다만 **슬라이드 덱을 업로드하고 슬라이드 단위 citation의 정밀도를 사람이 측정한 연구는 찾지 못했습니다.** 우리 실험(같은 덱, 같은 LLM, prompted baseline 대 파이프라인, 그리고 선택적으로 Chat UI baseline)은 이 공백을 채우는 소규모 증거로 서술할 수 있습니다.

---

## 7. 위험 요소와 한계

1. **표본이 작음**: 시스템당 50–150 facts, 5–10 talks로는 CI가 넓습니다(§5.3). "검증되었다"가 아니라 "파일럿 추정치(95% CI 제시)"로 서술해야 합니다.
2. **자기 주석 편향**: 개발자가 주석자입니다. 블라인드, 가이드라인 사전 고정, 외부 주석자 subset으로 완화합니다.
3. **부분 지지(PAR) 처리 방식이 수치를 크게 바꿈**: strict와 lenient를 모두 사전에 정해 보고합니다.
4. **검증기의 언어 한계**: 공개 소형 검증기는 사실상 영어 전용입니다. 한국어는 LLM judge나 상용 HHEM-2.3에 의존해야 하고, 한국어 성능 근거는 부족합니다.
5. **OCR과 조각 텍스트**: OCR 텍스트는 검증 정확도를 낮춥니다(AtomCite: Tesseract 약 84% vs 이미지 인식 약 93%). 조각 bullet은 NLI의 문맥 불일치 오류를 유발할 수 있습니다. 슬라이드 제목과 발표 맥락을 premise에 넣어 완화합니다.
6. **벤치마크 수치를 그대로 옮기기 어려움**: LLM-AggreFact 약 75%와 FaithBench 약 50%의 차이처럼 분포가 바뀌면 정확도가 크게 변합니다. 우리 데이터에서 직접 검증해야 합니다.
7. **LLM judge 편향과 버전 변동**: 같은 계열 judge는 자기 선호 편향이 있습니다. snapshot 버전, 프롬프트, temperature를 기록하고 고정합니다.
8. **baseline 공정성**: 범용 LLM이 citation을 달지 않으면 citation 지표가 정의되지 않습니다. prompted baseline(같은 입력과 ID 제공)을 주 비교로 두고, Chat UI 비교는 보조로 둡니다.
9. **atomic 분해의 재량**: baseline 텍스트 분해 방식이 분모를 바꿉니다. 분해 규칙을 사전에 정하고, 분해 결과도 2인이 확인합니다.
10. **API 변화**: Gemini 문서 형식이 2026년에 Interactions API로 바뀌는 등 공급자 문서가 자주 변합니다. 문서 열람일과 모델 버전을 보고서에 기록합니다.
11. **벤더 수치와 preprint**: Anthropic의 "15%", Endex의 "10% → 0%"는 독립 검증이 아닙니다. AtomCite와 Hagar et al.은 preprint입니다.
12. **검증기의 과잉 플래그**: "근거 부족"이 많아지면 정확도는 오르지만 효용이 떨어집니다. M9(yield)를 함께 보고합니다.

---

## 8. 출처 목록

**프레임워크와 지표**
- AIS, Rashkin et al.: https://arxiv.org/abs/2112.12870 , https://arxiv.org/html/2112.12870v2 [opened]
- ALCE, Gao et al. 2023: https://arxiv.org/abs/2305.14627 (HTML: https://arxiv.org/html/2305.14627) [opened]
- FActScore, Min et al. 2023: https://arxiv.org/abs/2305.14251 [opened]
- RAGAS Faithfulness: https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/ [opened]
- TRUE, Honovich et al. 2022: https://arxiv.org/abs/2204.04991 [opened]
- AttributionBench, Li et al. 2024: https://arxiv.org/abs/2402.15089 [opened]. ACL Anthology https://preview.aclanthology.org/setup/2024.findings-acl.886 [snippet]
- LongCite: https://arxiv.org/html/2409.02897 [opened]
- CiteEval, Xu et al. 2025: https://arxiv.org/abs/2506.01829 [snippet]
- AtomCite 2026: https://arxiv.org/abs/2609.05802 , https://arxiv.org/html/2609.05802 [opened]
- ExpertQA: https://arxiv.org/html/2309.07852v2 [opened]
- SourceCheckup (Nat. Commun. 2025): https://pmc.ncbi.nlm.nih.gov/articles/PMC12003634/ [opened]

**검증기**
- LLM-AggreFact leaderboard: https://llm-aggrefact.github.io/ [opened]
- MiniCheck paper: https://arxiv.org/abs/2404.10774 , https://arxiv.org/html/2404.10774 [opened]. Code: https://github.com/Liyan06/MiniCheck [opened]
- MiniCheck-Flan-T5-Large: https://huggingface.co/lytang/MiniCheck-Flan-T5-Large [opened]
- Bespoke-MiniCheck-7B: https://huggingface.co/bespokelabs/Bespoke-MiniCheck-7B [opened]
- HHEM-2.1-Open: https://huggingface.co/vectara/hallucination_evaluation_model [opened]. HHEM 다국어: https://www.vectara.com/blog/hhem-expanded-language-support [opened], https://docs.vectara.com/docs/release-notes [snippet]
- AlignScore: https://github.com/yuh-zha/AlignScore [opened]
- DeBERTa-v3-large NLI: https://huggingface.co/MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli [opened]
- mDeBERTa multilingual NLI: https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7 [opened]
- FactCG: https://arxiv.org/abs/2501.17144 [snippet]
- Granite Guardian: https://www.ibm.com/granite/docs/models/guardian [snippet]
- Vertex AI Check Grounding: https://docs.cloud.google.com/generative-ai-app-builder/docs/check-grounding [opened]
- FaithBench: https://arxiv.org/abs/2410.13210 [opened]
- QuanTemp: https://arxiv.org/abs/2403.17169 [opened]
- Reference (In-)Determinacy in NLI: https://preview.aclanthology.org/dashboard/2025.findings-naacl.450 [snippet]
- K-HALU: https://proceedings.iclr.cc/paper_files/paper/2025/hash/cfcadfe84ee49908cde1fc2992c38d20-Abstract-Conference.html [snippet]. K-FinHallu: https://arxiv.org/abs/2605.29523 [opened, abstract]
- LLM judge self-preference: https://arxiv.org/abs/2404.13076 [opened]. Judging the Judges: https://arxiv.org/abs/2406.12624 [opened]

**공급자 기능과 생성 기법**
- Anthropic Citations: https://platform.claude.com/docs/en/build-with-claude/citations [opened]
- Anthropic Citations 발표: https://claude.com/blog/introducing-citations-api [opened]
- Anthropic Reduce hallucinations: https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations [opened]
- OpenAI File search: https://developers.openai.com/api/docs/guides/tools-file-search [opened]. Retrieval(chunking): https://developers.openai.com/api/docs/guides/retrieval [opened]. Forum: https://community.openai.com/t/file-search-annotations-reference-a-file-rather-than-a-chunk/1367438 [snippet]
- OpenAI Structured Outputs: https://developers.openai.com/api/docs/guides/structured-outputs [opened]
- Gemini File Search: https://ai.google.dev/gemini-api/docs/file-search [opened]. Google Search grounding: https://ai.google.dev/gemini-api/docs/google-search [opened]
- Attribute First, then Generate (ACL 2024): https://arxiv.org/abs/2403.17104 [opened]

**범용 LLM 측정 연구**
- Hagar et al. 2025: https://arxiv.org/html/2509.25498v1 [opened]
- Tozuka et al. NotebookLM: https://arxiv.org/abs/2410.10869 [opened]. PubMed https://pubmed.ncbi.nlm.nih.gov/39585559/ [snippet]
- Vectara leaderboard: https://github.com/vectara/hallucination-leaderboard [opened]
- FACTS Grounding: https://deepmind.google/discover/blog/facts-grounding-a-new-benchmark-for-evaluating-the-factuality-of-large-language-models/ [opened], https://arxiv.org/abs/2501.03200 [opened, abstract]
- Liu, Zhang, Liang 2023: https://arxiv.org/abs/2304.09848 [opened]
- Magesh et al. 2024: https://arxiv.org/abs/2405.20362 [opened]

**통계**
- Miller 2024, Adding Error Bars to Evals: https://arxiv.org/html/2411.00640v1 [opened]
- Cohen's kappa (Landis & Koch 1977; Sim & Wright 2005 요약): https://en.wikipedia.org/wiki/Cohen%27s_kappa [opened]
- Binomial proportion CI (Wilson 1927; Brown, Cai & DasGupta 2001): https://en.wikipedia.org/wiki/Binomial_proportion_confidence_interval [opened]
