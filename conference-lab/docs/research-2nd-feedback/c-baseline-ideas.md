# Conference Lab "내 연구 연결": 범용 LLM 대비 차별성 파일럿 설계 리서치

작성일: 2026-11-02 · 범위: (1) RAG vs long-context 근거, (2) 공정한 baseline 설계, (3) LLM 생성 연구 아이디어 평가, (4) 소규모 파일럿 방법론, (5) 유사 시스템

표기 규칙
- **[opened]**: 원문 페이지(arXiv abs/HTML, PDF 본문, 공식 help 문서)를 직접 열어 확인한 주장. 단, 페이지 요약은 fetch 도구가 만든 것이라 표·수치는 최종 보고서에 넣기 전에 원문 PDF로 한 번 더 확인하는 것을 권장한다.
- **[snippet]**: 검색 결과 스니펫이나 2차 요약에서만 확인한 주장. 인용하기 전에 원문을 확인해야 한다.
- **[계산]**: 이 문서에서 직접 계산한 값 (Python, 정확 이항검정과 Wilson 구간).
- **[추론]**: 문헌을 바탕으로 한 저자의 해석. 문헌에 직접 나온 말이 아니다.

---

## 0. 핵심 결론 (TL;DR)

1. **덱 하나 단위 분석에서는 "RAG 덕분에 범용 LLM보다 낫다"는 주장을 하면 안 된다.** 강한 모델과 짧은 문맥 조건에서는 문서 전체를 넣는 long-context(LC)가 평균적으로 RAG와 같거나 더 좋다 (Li et al. 2024; LaRA 2025). 15–40장짜리 덱 1개는 거의 확실히 이 조건에 해당한다 [추론]. 따라서 덱 1개 분석의 차별점은 retrieval이 아니라 다음 네 가지에서 나와야 한다: ① 프로필·노트·덱의 자동 결합(재입력 부담 감소), ② 출력 스키마, ③ 슬라이드 ID 인용 검증, ④ 사후 재탐색(re-finding).
2. **retrieval이 이길 만한 곳**: 학회 전체(수십–수백 개 발표)를 대상으로 한 교차 덱 탐색, 비용·지연, 그리고 "덱에 없는 내용은 없다고 말하기"(LaRA의 hallucination-detection 과제에서 RAG가 우세). 입력 길이만 늘어나도 성능이 떨어진다는 근거(NoLiMa, Du et al. 2025, Chroma "context rot")가 이 방향을 받쳐 준다.
3. **"내 연구와 어떻게 연결되나?"라는 질문은 Li et al. 2024가 꼽은 RAG 실패 유형(general query, implicit query)에 해당한다.** 그래서 덱 1개 분석에서는 retrieval로 슬라이드를 걸러 내지 말고, **덱 전체를 넣고 retrieval은 인용과 정렬에만 쓰는 하이브리드**를 권장한다 [추론].
4. **권장 파일럿 조건** (모두 같은 모델 스냅샷, 같은 덱 텍스트, 같은 프로필):
   - **B0** = API + 덱 전체 + 프로필 + 자유형 요청 ("ChatGPT에 다 붙여넣은 사람"의 이상적 상한)
   - **B1** = B0 + 우리 출력 스키마와 지시문 (검증 단계 없음)
   - **Ours** = 전체 파이프라인 (노트, 슬라이드 선택, 스키마, 인용 검증)
   - (선택) **B2** = 소비자 UI (NotebookLM/Gemini Notebook 또는 ChatGPT Projects)를 스크립트대로 사용. 품질 비교보다는 **재입력 부담 측정**과 생태적 비교에 쓴다.
   - (선택) **Ours−profile** = 개인화 효과 분리
   - 대비별 의미: B1−B0 = 프롬프트·스키마 가치, Ours−B1 = 파이프라인(검증·노트·선택) 가치, B2 vs Ours = 실사용 부담과 종단 간 차이.
5. **평가**: 프로필 주인이 **블라인드 쌍대 선호**(주 지표)를 판정하고, 5개 항목 1–5점(보조)을 매긴다. 근거성은 팀원 2명이 fact 단위로 "인용 슬라이드가 지지하는가"를 판정한다 (ALCE/Liu et al. 방식, Cohen's κ 보고). **LLM-as-judge는 보조로만 쓴다.** Si et al.에서 LLM 평가자의 인간 합치도는 balanced accuracy 53.3%로, 인간끼리의 56.1%보다도 낮았다.
6. **규모**: 프로필 6–8명 × 덱 3개 = 쌍 18–24개. 이 규모에서는 승률이 75% 이상일 때만 검정력이 0.6 안팎이다 [계산]. 따라서 결과는 "효과 추정과 실현 가능성 확인"으로 보고하고, 확증으로 내세우지 않는다 (Leon et al. 2011).
7. **가장 가까운 선행 시스템**: PaperWeaver (CHI'24, 사용자 수집 논문 맥락으로 추천 논문 설명), Synergi (UIST'23, GPT-4 단독 조건을 같은 입력으로 만들어 블라인드 전문가 평가), IdeaSynth (CHI'25), Scideator. "학회 발표 덱 + 참석자 연구 프로필 → 슬라이드 인용 아이디어"를 하는 시스템은 이번 검색에서 찾지 못했다 (검색 범위의 한계는 있다).

---

## 1. RAG vs Long-context: 무엇이 언제 이기나

### 1.1 주요 근거

| 연구 | 설정 | 핵심 결과 | 표기 |
|---|---|---|---|
| Li, Li, Zhang, Mei, Bendersky. *Retrieval Augmented Generation or Long-Context LLMs? A Comprehensive Study and Hybrid Approach*. EMNLP 2024 Industry | Gemini-1.5-Pro, GPT-4O, GPT-3.5-Turbo, 공개 장문 QA | 자원이 충분하면 LC가 평균적으로 RAG보다 좋음 (LC 우위: Gemini +7.6%, GPT-4O +13.1%, GPT-3.5 +3.6%). 질의의 63%에서 RAG와 LC 예측이 완전히 같음. Self-Route(모델이 스스로 RAG/LC를 고름)는 비용을 Gemini 65%, GPT-4O 39% 줄이면서 LC와 비슷한 성능. RAG 실패 유형: (A) 다단계 추론, (B) general query, (C) 길고 복잡한 질의, (D) implicit query (문서 전체를 이해해야 하는 질의). | [opened] |
| Li, Zhang, Jiang 외. *LaRA: … No Silver Bullet for LC or RAG Routing*. ICML 2025 (PMLR 267) | 2,326개 케이스, 4개 과제(location, reasoning, comparison, hallucination detection), 3종 장문, 오픈 7개 + 상용 4개 모델 | 32k에서는 LC가 평균 +2.40%, 128k에서는 RAG가 +3.68%. GPT-4o, Claude-3.5-Sonnet처럼 장문 능력이 강한 모델은 대체로 LC 우세. 약한 모델일수록 RAG 이득이 큼. comparison 과제는 LC가 크게 우세 (32k에서 15.22%, 128k에서 14.30%). hallucination detection은 RAG가 큰 모델·작은 모델 모두에서 우세하며, "LC는 환각·오답을 더 많이 생성". LC에는 lost-in-the-middle 효과가 있고 RAG 정확도는 답의 위치와 무관하게 안정적. | [opened] (ICML 게재는 [snippet]) |
| Li, Cao, Ma, Sun. *Long Context vs. RAG for LLMs: An Evaluation and Revisits*. arXiv 2501.01880 | 외부 문맥 없이 풀리는 질문을 제거하고 재평가 | QA 벤치마크에서는 LC가 대체로 우세 (특히 Wikipedia 기반). 요약 기반 retrieval은 LC에 근접, chunk 기반 retrieval은 뒤처짐. 대화 기반·일반 질의에서는 RAG가 유리. | [opened] |
| Xu et al. *Retrieval meets Long Context LLMs*. ICLR 2024 | Llama2-70B 등, 9개 장문 과제 | 4K 모델 + retrieval이 16K 확장 모델과 비슷한 성능. retrieval은 문맥 창 크기와 무관하게 성능을 올림 (32K 모델 포함). | [opened] |
| Liu et al. *Lost in the Middle*. TACL | 다문서 QA, key-value retrieval | 관련 정보가 입력의 처음이나 끝에 있을 때 성능이 가장 높고, 중간에 있으면 크게 떨어짐. | [opened] |
| Jin, Yoon, Han, Arik. *Long-Context LLMs Meet RAG*. arXiv 2410.05983 | 검색 passage 수를 늘리는 실험 | passage를 늘리면 품질이 처음엔 오르다 떨어지는 역U자 패턴. 원인은 그럴듯한 hard negative. 재정렬로 일부 완화. | [opened] |
| Yu, Xu, Akkiraju. *In Defense of RAG in the Era of Long-Context LMs* (OP-RAG). arXiv 2409.01666 | ∞Bench En.QA | 검색 chunk를 원문 순서대로 유지하면, 훨씬 적은 토큰으로 LC 전체 입력보다 높은 점수를 얻는 지점이 있음 (보도된 수치: 44.43 F1 vs LC 34.32). | [snippet] |
| Modarressi et al. *NoLiMa*. ICML 2025 | 질문과 needle이 어휘적으로 겹치지 않는 조건 | 128K 이상을 표방하는 13개 모델 중 11개가 32K에서 짧은 입력 대비 50% 미만으로 떨어짐. GPT-4o는 99.3%에서 69.7%로 하락. | [opened] (HF 페이지) |
| Du et al. *Context Length Alone Hurts LLM Performance Despite Perfect Retrieval*. Findings of EMNLP 2025 | 수학, QA, 코딩 | 관련 정보를 모두 찾을 수 있는 조건에서도 입력 길이만 늘면 13.9%–85% 하락. 무관한 토큰을 공백으로 바꾸거나 마스킹해도 하락. 대안은 "근거를 먼저 인용(recite)한 뒤 풀기". | [opened] |
| Chroma. *Context Rot* (기술 보고서, 2025-07) | 18개 모델 | 입력 길이가 늘면 단순 과제에서도 성능이 불균일하게 떨어지고, 주제가 비슷한 distractor일수록 더 해로움. | [snippet] |
| Ma et al. *MMLongBench-Doc*. NeurIPS 2024 D&B | 평균 49.4쪽, 20,971 텍스트 토큰짜리 PDF 130개 | 최고 성능 GPT-4o도 F1 42.7%. LVLM 14개 중 12개가 OCR 텍스트를 받은 text-only LLM보다 못함. | [opened] |
| Tanaka et al. *SlideVQA*. AAAI 2023 | 슬라이드 덱 2.6k개 (덱당 20장) | 덱 단위 QA에서 근거 슬라이드 선택과 답변을 함께 수행해야 하며, 인간과의 격차가 큼. | [snippet] |

### 1.2 "덱 1개(15–40장)" vs "다문서"

- **덱 1개.** 우리 덱의 텍스트 토큰 수는 직접 재야 한다. 다만 MMLongBench-Doc의 문서(평균 49.4쪽, 약 2.1만 토큰)보다 텍스트 밀도가 낮은 15–40장 슬라이드라면 대부분 32k 이하일 것으로 본다 [추론]. LaRA의 32k 결과와 Li et al. 2024를 보면, 이 조건에서 강한 상용 모델은 **덱 전체를 넣는 것이 RAG보다 같거나 낫다**. Lost-in-the-middle과 context rot은 수천 토큰 수준에서는 상대적으로 약할 것으로 예상된다 [추론]. 단, NoLiMa와 Du et al.처럼 문맥이 길어지면 효과가 커진다.
- **"내 연구 연결" 질의의 성격.** "이 발표가 내 연구 문제에 어떻게 쓰일 수 있나?"는 특정 슬라이드를 가리키지 않는 general/implicit 질의이고, 프로필 텍스트로 슬라이드를 검색하면 관련성이 암묵적인 슬라이드(예: 한계 슬라이드, 실험 설정 슬라이드)를 놓칠 수 있다. 이것은 Li et al. 2024의 실패 유형 (B), (D)에 해당한다 [추론].
- **다문서 (세션 전체, 학회 전체).** 덱 수십–수백 개를 한 번에 넣으면 문맥 창을 넘거나, 넘지 않더라도 길이 자체로 성능이 떨어지고 (Du et al.; NoLiMa; context rot), 비용·지연이 커진다. 여기서는 retrieval과 라우팅(Self-Route류)이 합리적이다. 단, LaRA에서는 **여러 덩어리를 비교해야 하는 comparison 과제에서 RAG가 크게 졌다**. "여러 발표 비교" 기능은 retrieval만으로는 약할 수 있다.

### 1.3 우리 파이프라인이 "ChatGPT/Claude/Gemini/NotebookLM에 PDF 업로드"를 이길 곳과 질 곳 [추론, 위 근거 기반]

| 상황 | 예상 | 근거 |
|---|---|---|
| 덱 1개, 사용자가 프로필까지 정성껏 붙여넣은 경우의 아이디어 질 | **비슷하거나 질 수 있음** | 강한 모델과 짧은 문맥에서는 LC가 RAG 이상 (Li 2024; LaRA 32k). |
| 덱 1개, fact의 슬라이드 단위 인용 정확도 | **이길 가능성 있음.** 단, retrieval 덕분이 아니라 인용 검증 단계와 슬라이드 ID 구조 덕분 | 생성형 검색엔진은 문장의 51.5%만 인용으로 완전히 지지되고 인용 정밀도는 74.5% (Liu, Zhang, Liang 2023). ALCE에서는 최고 모델도 50%가 인용 지지 불완전 (Gao et al. 2023). NotebookLM FAQ는 "소스가 너무 짧으면 특정 구절 대신 문서 전체를 참조"한다고 밝힘. |
| "덱에 없는 내용" 억제 | 이길 가능성 있음 | LaRA hallucination detection에서 RAG 우세. |
| 재입력 부담 (프로필·노트·덱 확보) | **가장 유력한 차별점.** 단, ChatGPT/Claude Projects로 줄일 수 있음 | ChatGPT Projects는 파일, 프로젝트 지시문, 프로젝트 메모리, 과거 대화 참조를 지원하고 [opened], Claude Projects도 프로젝트 지식을 지원함 [opened]. |
| 세션·학회 단위 교차 탐색 | 이길 가능성 있음 (규모가 클수록) | 길이 증가에 따른 성능 저하, 비용, Self-Route의 비용 절감. |
| 여러 발표의 정밀 비교 | 질 수 있음 | LaRA comparison 과제는 LC 우세. |

**설계 권고 [추론]**: 덱 1개 분석 = "덱 전체(슬라이드 ID 포함) + 프로필 + 노트를 문맥에 넣고, retrieval 점수는 인용 후보와 정렬에만 사용". 덱 여러 개 = retrieval/라우팅. 중간 보고서에서는 이 판단을 문헌과 함께 쓰면 "왜 RAG인가?"라는 질문에 미리 답할 수 있다.

---

## 2. 공정한 baseline 설계

### 2.1 소비자 UI vs 같은 모델 API: 무엇이 "범용 LLM" 조건으로 더 공정한가

결론: **주 비교는 API 기반(B0/B1)**, **소비자 UI(B2)는 보조 비교**로 두는 이중 구조가 가장 방어하기 쉽다.

| 위협 | 내용 | 근거 |
|---|---|---|
| 숨겨진 system prompt | claude.ai와 앱은 별도 system prompt를 쓰고 주기적으로 갱신하며, "이 system prompt 업데이트는 Claude API에는 적용되지 않는다"고 명시함 | Anthropic 문서 [opened] |
| 파일 파싱·검색 방식 차이 | Claude Projects는 프로젝트 지식이 문맥 한계에 가까워지면 자동으로 RAG 모드로 전환함 [opened]. ChatGPT 파일 FAQ: PDF의 텍스트와 이미지를 분석할 수 있으나 "GPT 지식/프로젝트 파일은 채팅 첨부와 다르게 처리"되고 "내장 이미지가 자동으로 포함되지 않을 수 있음". 파일당 200만 토큰 상한 [opened, r.jina.ai 리더 경유]. 플랜별로 PDF 이미지 처리가 다르다는 과거 버전 스니펫도 있음 [snippet]. NotebookLM(현재 명칭 "Gemini Notebook"): 소스당 50만 단어/200MB, 업로드한 소스로만 답하고, 짧은 소스는 문서 전체를 참조할 수 있음 [opened]. | 각 공식 문서 |
| 모델 불일치와 드리프트 | 같은 "GPT-4"라도 2023년 3월과 6월에 소수 판별 정확도가 84%에서 51%로 바뀜 | Chen, Zaharia, Zou 2023 [opened] |
| 비결정성 | "결정적" 설정에서도 실행 간 정확도가 최대 15% 변동하고, 출력 문자열이 같은 경우는 드묾 (Atil et al.) [opened]. 원인 중 하나는 서버 부하에 따른 batch 크기 변화 (Thinking Machines, 2025-09-10) [opened] | |
| 프롬프트 형식 민감도 | 의미가 같은 형식 변경만으로 최대 76%p 차이 (LLaMA-2-13B, few-shot). 한 가지 형식으로만 모델을 비교하지 말고 범위를 보고하라고 권고 | Sclar et al. ICLR 2024 [opened] |
| 출력 형식 제약 | JSON 등으로 형식을 제약하면 추론 성능이 유의하게 떨어질 수 있음 → 우리 스키마가 오히려 손해일 수 있으므로 B1으로 분리해서 봐야 함 | Tam et al. 2024 [opened] |
| 폐쇄 모델 baseline 문제 | "열려 있지 않고 합리적으로 재현할 수 없는 것은 필수 baseline이 될 수 없다" | Rogers et al. 2023 블로그 [snippet] |
| HCI 연구의 LLM 의존 | CHI 2020–24 LLM 논문 153편이 압도적으로 폐쇄 모델을 쓰며, 저자들도 타당성·재현성 우려를 자주 제기함 | Pang et al. CHI'25 [opened] |

### 2.2 선행 연구는 "vs ChatGPT"를 어떻게 설득력 있게 짰나

| 연구 | baseline 구성 | 배울 점 |
|---|---|---|
| **Synergi** (UIST'23) | 사람이 개입하지 않는 GPT-4 조건. OpenAI Playground에서 **처리 조건과 같은 citation context를 입력**, temperature 1, 최대 2,048 토큰, 입력당 2회 샘플링. 이후 **수작업으로 형식을 통일·블라인드**해 전문가 2명이 평가. 주 연구는 N=12 within-subjects (Latin square 역균형). | overall helpfulness: Synergi 5.6 vs GPT-4 4.0 vs Threddy 기반 3.0 (7점; Mann-Whitney U=7, p=.036; Wilcoxon W=4, p=.003). **관련성(relevance)은 차이 없음** (5.4 vs 5.7). **문헌 근거 지지 정도에서 큰 차이** (5.5 vs 2.2). 우리 가설("근거성에서 차별, 관련성은 비슷")과 거의 같은 패턴. [opened, PDF 본문] |
| **OpenScholar** (arXiv 2411.14199; Nature 2026 [snippet]) | GPT-4o 단독 vs **같은 GPT-4o에 OpenScholar 파이프라인** (OpenScholar-GPT4o) vs PaperQA2 | 같은 모델에 파이프라인 유무만 바꾸는 대비. GPT-4o는 인용을 78–90% 지어냄. 파이프라인으로 정확성 +12%. 전문가 선호도는 GPT-4o 32% vs OpenScholar-GPT4o 70%. [opened] |
| **Scideator** (arXiv 2409.14634) | **같은 backbone LLM에서 facet 모듈만 뺀** baseline (시작 논문 선택, 자유 지시 가능) | N=22 within, 20분씩, 순서 무작위. CSI 중앙값 70.5 vs 61.0 (Wilcoxon p<.01). [opened] |
| **IdeaSynth** (CHI'25) | "강한 LLM baseline": 같은 facet 헤더 템플릿 + 논문 검색 + **같은 LLM과 같은 system prompt를 쓰는 Q&A 챗** + AI 글쓰기 보조 | N=20 within, 2×2 역균형. 아이디어 품질은 **참가자 자기평가** (novelty, impact, specificity, feasibility, relevance). [opened] |
| **PaperWeaver** (CHI'24) | LLM이 아닌 baseline (관련연구 발췌)으로 **정보량을 맞춤** | N=15 within, 역균형. 정보량을 맞추려는 의도를 명시. [opened] |

**정리 [추론]**: 설득력 있는 "vs ChatGPT" 설계의 공통점은 다음 세 가지다. ① **같은 모델과 같은 입력 정보**로 파이프라인 유무만 바꾼다. ② 출력 **형식을 통일하고 블라인드**한다. ③ 소비자 UI 비교는 하더라도 **설정(날짜, 모델명, 플랜, 프롬프트)을 기록**하고 한계로 명시한다.

### 2.3 제안 조건과 각 조건이 분리하는 것

공통 통제: 같은 모델 스냅샷 ID, 같은 temperature, 같은 덱 텍스트 추출본 (슬라이드 번호 포함), 같은 프로필 텍스트, 같은 노트 (정보 동등성 원칙: Ours만 받는 정보가 없도록).

| 조건 | 구성 | 시뮬레이션하는 것 |
|---|---|---|
| **B0: Naive general LLM** | API. system prompt 없음. user 메시지 = 프로필 + 덱 전체 + 노트 + 자유형 요청 (예: "이 발표가 내 연구에 어떻게 도움이 될지 분석하고 아이디어를 제안해 줘") | 맥락을 **완벽하게 붙여넣은** 범용 챗봇 사용자 (품질의 이상적 상한. 실제 사용자는 이보다 적게 붙여넣음) |
| **B1: General LLM + our prompt/schema** | B0 + 우리 지시문과 출력 스키마 (fact + 슬라이드 ID, 적용 아이디어, 조건·한계, 후속 실험, "AI 제안, 연구자 검토 필요" 라벨, novelty 판단 금지). retrieval·검증 없음, 덱 전체 사용 | 우리 프롬프트를 복사해 범용 챗봇에 넣은 사람 |
| **Ours** | 전체 파이프라인 (덱 전체 또는 슬라이드 선택 + 스키마 + 인용 검증 + 노트 결합) | 제품 |
| **B2 (선택): Consumer UI** | NotebookLM/Gemini Notebook, 또는 ChatGPT(Projects 포함). 고정 스크립트로 수행하고 날짜, 모델 표시명, 플랜 기록 | 실제 사용 환경. **재입력 부담과 시간** 측정이 주목적 |
| **Ours−profile (선택 ablation)** | Ours에서 프로필만 제거 | 개인화 효과 |

| 대비 | 분리하는 가치 |
|---|---|
| B1 vs B0 | 프롬프트·스키마의 가치. 범용 LLM에 우리 프롬프트만 줘도 되는가? |
| Ours vs B1 | 파이프라인(인용 검증, 슬라이드 선택, 노트 결합)의 가치. 덱 1개에서는 이 차이가 작을 수 있음 (1장 참고) |
| Ours vs Ours−profile | 개인화(프로필)가 적합도를 실제로 만드는가 |
| Ours vs B2 | 맥락 통합(재입력 부담)과 실사용 품질. 모델, 숨은 프롬프트, 파서가 모두 다르므로 **원인 귀속은 불가**하다고 명시 |

정직한 해석 규칙 [추론]:
- B1 ≈ Ours가 나오면 "품질 차이는 주로 프롬프트에서 나온다"고 인정한다. 그러면 차별점은 **부담·재탐색·검증 가능성**으로 이동한다.
- B0 > B1이 나오면 스키마가 추론을 해칠 가능성(Tam et al.)을 점검한다.
- 비결정성 대응: 조건마다 k=3회 생성하고, **평가에 쓸 샘플을 미리 정한다** (예: 첫 번째). 3회 간 변동(인용 정확도 등)도 함께 보고한다.

---

## 3. LLM 생성 연구 아이디어 평가

### 3.1 문헌 요약

| 연구 | 설계 | 지표·척도 | 주요 결과 | 표기 |
|---|---|---|---|---|
| Si, Yang, Hashimoto. *Can LLMs Generate Novel Research Ideas?* (ICLR 2025 [snippet]) | 아이디어 작성 49명, 리뷰 79명 (고유 104명), 조건 3개 × 아이디어 49개, 리뷰 298개. 7개 주제 매칭, 공통 템플릿, LLM 기반 스타일 정규화 + 1저자 수동 확인, 블라인드 | Novelty, Excitement, Feasibility, Expected Effectiveness, Overall (1–10) + 근거 서술 + 확신도 (1–5) | AI novelty 5.64 vs 인간 4.84 (p<.01). Feasibility 6.61 vs 6.34 (n.s.). 파일럿에서 전문가가 AI/인간 아이디어를 구분한 정확도 50%. **LLM 평가자 합치도: Claude-3.5 pairwise 53.3%, direct 51.7%, GPT-4o direct 50.0%, pairwise 45.0% (balanced accuracy). 인간 리뷰어 간 56.1%** (NeurIPS 2021 66.0%, ICLR 2024 71.9%) | [opened] |
| (같은 저자) Feasibility anchor | — | "평범한 CS 박사과정생이 1–2개월 안에 실행할 수 있는가". 아이디어 템플릿: Title, Problem, Motivation, Proposed Method, Step-by-Step Experiment Plan, Test Case Examples, Fallback Plan | — | [opened] |
| Si, Hashimoto, Yang. *The Ideation-Execution Gap* (arXiv 2506.20803) | 43명이 아이디어를 실제로 실행 (각 100시간 이상) | 실행 전후 리뷰 점수 비교 | LLM 아이디어가 실행 후 novelty, excitement, effectiveness, overall에서 인간 아이디어보다 유의하게 더 많이 하락했고 (p<.05), 여러 지표에서 순위가 역전됨 | [opened] |
| Baek et al. *ResearchAgent* (NAACL 2025) | 전문 연구자 10명이 **자기 논문에서 생성된 아이디어**를 평가 (아이디어 150개) | 문제 평가 항목: Clarity, Relevance, Originality, Feasibility, Significance. 점수 + 쌍대 비교 | 인간 간: Spearman 0.83/0.76/0.67, 쌍대 κ 0.62/0.62/0.41 (문제/방법/실험). 인간–모델: Spearman 0.64/0.58/0.49, κ 0.71/0.62/0.52 | [opened] |
| Li et al. *Chain of Ideas* (Findings of EMNLP 2025 [snippet]) | Idea Arena: round-robin, ELO, **순서를 바꿔 두 번 판정** | Novelty, Significance, Clarity, Feasibility, Expected Effectiveness | GPT-4o 판정과 인간 10명의 합치도 평균 70.8% (Novelty 66.5%부터 Clarity 76.3%까지) | [opened] |
| Wang, Downey, Ji, Hope. *SciMON* (ACL 2024) | 배경 문맥 → 문헌 기반 아이디어 | — | GPT-4 아이디어는 기술적 깊이와 novelty가 낮은 경향 | [opened] |
| Guo et al. *IdeaBench* (arXiv 2411.02429) | GPT-4o가 사용자가 지정한 지표로 순위 → "Insight Score" | — | 개인화된 지표 기반 평가 프레임 | [opened] |
| Radensky et al. *Scideator* | N=22 within | CSI, 7점 "newness" | novelty checker가 참가자의 확신을 유의하게 높이지 못함 | [opened] |
| Liu et al. *CoQuest* (CHI'24) | N=20 HCI 연구자, within | 참가자가 직접 RQ를 평가: novelty, value, surprise, relevance (5점) | breadth-first는 창의성·신뢰 설문에서 높고, depth-first는 개별 RQ의 novelty·surprise가 높음 | [opened] |
| Pu, Feng, Grossman. *IdeaSynth* (CHI'25) | N=20 within | 자기평가: novelty, impact, **specificity**, feasibility, **relevance** | 대안 탐색 5.40 vs 3.65 (p<.01). 저자들은 "아이디어 품질 평가는 추가 연구가 필요"하다고 씀 | [opened] |
| LigBench (arXiv 2608.13136, 2026) | 아이디어 100쌍 | 쌍대 판정 | LLM과 전문가 합치도 약 71/79/73% (rating/contribution/soundness) | [snippet] |
| Zheng et al. *LLM-as-a-Judge* (NeurIPS 2023 D&B) | MT-Bench, Chatbot Arena | — | GPT-4 판정의 인간 합치도 80% 이상. 단, position, verbosity, self-enhancement 편향 있음 | [opened] |
| Panickssery et al. 2024 | — | — | LLM 평가자는 자기 출력을 알아보고 더 높게 평가함 (self-preference) | [opened] |

**LLM-as-judge 신뢰도 정리.** 증거가 엇갈린다. 범용 대화 품질에서는 80% 이상(Zheng), 아이디어 쌍대 판정에서는 약 71%(CoI, LigBench)가 보고되었다. 하지만 **실제 전문가 리뷰와 맞춘 엄격한 설정**(Si et al.)에서는 LLM 판정이 우연 수준(약 50%)이었고, 인간끼리의 합치도(56.1%)도 낮았다. 더구나 실행 후에는 평가 자체가 뒤집힐 수 있다 (ideation-execution gap). → **LLM judge는 보조 지표로만** 쓰고, 다음을 지킨다: 생성 모델과 다른 계열의 모델 사용 (self-preference 회피), 좌우 순서 교체, 인간 판정과의 합치도를 함께 보고.

### 3.2 권장 루브릭: 프로필 주인이 평가자 (5항목 + 쌍대 선호)

근거: ResearchAgent는 자기 논문에서 나온 아이디어를 본인이 평가했고, IdeaSynth와 CoQuest는 참가자 자기평가를 썼다. specificity와 relevance 항목은 IdeaSynth를 따른다. feasibility anchor는 Si et al.을 개인에 맞게 바꾼 것이다. **novelty는 묻지 않는다.** 제품 원칙(AI는 novelty를 판단하지 않음)과 맞추고, 평가자가 혼자서 문헌 대비 novelty를 판정하기 어렵기 때문이다. 대신 "나에게 새로운가"만 묻는다.

**A. 쌍대 선호 (주 지표, 블라인드, 좌우 무작위)**: "내 연구를 다음 단계로 진행하는 데 어느 쪽이 더 도움이 되는가?" → 왼쪽 / 오른쪽 / 동률. 이유 1문장.

**B. 출력별 1–5점 (보조, 진단용)**

| 항목 | 질문 | 1점 anchor | 5점 anchor |
|---|---|---|---|
| R. 적합도 (Relevance-to-me) | 내 현재 연구 문제와 직접 연결되는가? | 내 연구와 무관하거나 일반론 | 내 현재 문제의 특정 부분(데이터, 방법, 평가)에 정확히 연결 |
| S. 구체성 (Specificity) | 무엇을, 어떤 데이터·변수·지표로 할지 명시되어 있는가? | 방향만 있음 ("~를 적용해 보라") | 입력, 조작, 측정 지표, 비교 대상까지 명시되어 바로 실험 계획으로 옮길 수 있음 |
| F. 실행 가능성 (Feasibility-for-me) | **내 자원으로 1–2개월 안에** 해 볼 수 있는가? (Si et al. anchor를 개인화) | 불가능하거나 전제가 틀림 | 며칠 안에 시작할 수 있음 |
| U. 유용성 (Usefulness) | 실제로 저장·시도·지도교수와 논의할 의향이 있는가? | 전혀 없음 | 확실히 시도·공유하겠다 |
| G. 근거 추적성 (Traceability) | 주장이 발표의 어느 부분에서 왔는지 확인할 수 있었고, 확인해 보니 맞았는가? | 출처를 알 수 없거나 틀림 | 슬라이드 단위로 바로 확인되고 정확함 |
| (선택) N. 나에게 새로움 | 내가 이미 생각했던 것인가? | 이미 하고 있거나 생각했음 | 처음 떠올린 연결 |

**C. 근거성 (팀 평가, 객관 지표)**: 출력의 각 "fact" 단위를 다음 중 하나로 판정한다: 인용 슬라이드가 **완전 지지 / 부분 지지 / 지지 안 함 / 인용 없음**. 여기서 ① 지지된 fact 비율 (citation recall 유사), ② 인용 정밀도, ③ 덱에 없는 내용을 덱 내용처럼 제시한 건수를 계산한다 (ALCE, Liu et al. 2023 방식). 팀원 2명이 30% 이상을 중복 판정하고 Cohen's κ를 보고한다. 참고로 PaperWeaver는 전문가 사실 오류 판정에서 α=0.41–0.55에 그쳤으므로, 판정 가이드라인과 예시를 먼저 맞춘다.

**D. 안전 점검 (이진)**: 아이디어가 novelty나 타당성을 단정했는가? 발표 내용을 왜곡했는가?

---

## 4. 소규모 파일럿 방법론

### 4.1 규모: 얼마면 의미가 있나

- HCI에서 가장 흔한 표본 크기는 12 (CHI 2014 논문 분석, Caine CHI'16. 중앙값이 아니라 최빈값) [snippet].
- 비교 대상 연구들: PaperWeaver N=15, Synergi N=12, CiteSee 실험실 연구 N=10, Scideator N=22, IdeaSynth N=20, CoQuest N=20 [opened].
- 파일럿은 효과 크기 추정이나 가설 검정이 아니라 실현 가능성을 보는 연구다 (Leon, Davis, Kraemer 2011) [snippet].

**정확 이항(sign) 검정의 검정력과 Wilson 95% CI [계산]** (양측 α=.05, 동률 제외, 쌍이 독립이라고 가정)

| 쌍 수 n | 유의에 필요한 승수 | 검정력 (실제 승률 .65) | .70 | .75 | .80 |
|---|---|---|---|---|---|
| 12 | 10 | .15 | .25 | .39 | .56 |
| 20 | 15 | .25 | .42 | .62 | .80 |
| 24 | 18 | .21 | .39 | .61 | .81 |
| 30 | 21 | .36 | .59 | .80 | .94 |
| 40 | 27 | .44 | .70 | .90 | .98 |

관측 승률이 70%일 때 Wilson 95% CI: n=20이면 [.48, .86], n=30이면 [.52, .83], n=40이면 [.55, .82] [계산].

**권장 규모**:
- 프로필 6–8명 (팀 2명 + 대학원생 4–6명. 주 분석은 팀 외부 평가자로 하고, 팀원 평가는 별도 보고) × 덱 3개 = **(프로필, 덱) 쌍 18–24개**.
- 조건 3개 (B0, B1, Ours) + 선택 조건 1개. 주 대비(예: Ours vs B1)를 **하나만 사전에 지정**한다.
- 같은 평가자가 여러 쌍을 판정하므로 독립성이 깨진다. 평가자별 결과를 함께 보고하고, 가능하면 평가자 무작위효과를 넣은 혼합 로지스틱 모형을 보조로 쓴다.
- 이 규모에서 "유의함"은 실제 승률이 80% 안팎일 때만 기대할 수 있다. 결과는 **승률 + CI 중심으로 서술**한다.

### 4.2 쌍대 선호 vs 절대 Likert

- 쌍대(상대) 판단을 주 지표로 쓰는 근거: Best-Worst Scaling이 같은 주석 수에서 rating scale보다 신뢰도가 높고, 특히 주석 수가 적을 때 차이가 크다 (Kiritchenko & Mohammad, ACL 2017) [snippet]. Si et al.의 LLM 평가에서도 pairwise(53.3%)가 direct(51.7%)보다 약간 나았다 [opened]. ResearchAgent는 점수와 쌍대를 함께 썼다 [opened].
- 절대 점수는 "왜 이겼는가"를 진단하는 데 쓴다 (적합도에서 이겼나, 근거성에서 이겼나). Synergi에서 관련성은 같고 근거성은 크게 달랐던 것처럼, 항목별로 보는 것이 차별점을 설명하는 데 핵심이다.
- 인간 평가 보고 관행은 van der Lee et al. 2021 (Computer Speech & Language 67) 체크리스트를 참고한다 [snippet].

### 4.3 블라인드와 역균형

- **출력 블라인드**: 조건마다 형식이 달라서 (B0는 자유형, B1/Ours는 구조화) 형식만 보고 조건을 알 수 있다. 대안 두 가지:
  - (a) 각 출력에서 fact 상위 N개와 아이디어 상위 3개를 **같은 카드 템플릿**으로 옮긴다. 모든 조건에 같은 "AI 제안" 라벨을 붙이고, 슬라이드 인용 표기를 통일한다.
  - (b) Si et al.처럼 LLM으로 스타일을 정규화한 뒤 사람이 내용 보존을 확인한다 (내용이 바뀔 위험이 있으므로 확인 필수).
  - 패킷은 생성에 참여하지 않은 팀원이 만들고, 좌우 순서는 무작위로 한다.
- **역균형**: 생성만 비교하는 평가에서는 패킷 안에서 조건 순서와 좌우를 무작위화한다. 사용자 과제(부담 측정)에서는 AB/BA 순서와 덱 배정을 Latin square로 역균형한다 (Synergi의 6 블록 Latin square, IdeaSynth의 2×2 참고).

### 4.4 통계와 보고

- 쌍대: 승/패/동률 수, 승률 (동률 제외 및 동률 절반 처리 두 가지 모두), **Wilson 95% CI**, 정확 sign 검정.
- 1–5점: 쌍별 차이에 **Wilcoxon signed-rank** (PaperWeaver, Synergi, Scideator 모두 사용), 효과 크기는 matched-pairs rank-biserial r. 중앙값과 IQR을 보고한다.
- 근거성: 조건별 지지 비율과 Wilson CI. 같은 덱에서 조건 간 비교는 McNemar 또는 쌍별 차이로 본다.
- 평가자 간 합치: 두 명이 명목 판정을 했으면 **Cohen's κ**, 순서형이면 weighted κ나 Krippendorff's α를 쓴다. 판정 가이드를 1차 보정한 뒤 본 판정을 한다 (PaperWeaver 방식).
- 다중 비교: 주 대비 1개만 확증 성격으로 두고, 나머지는 탐색적이라고 명시하거나 Holm 보정을 적용한다.
- 재현성 부록: 모델 ID와 스냅샷, 호출 날짜, temperature, 전체 프롬프트, 덱 텍스트 추출 방법, B2의 UI·플랜·날짜, k회 생성 사이의 변동.

### 4.5 "재입력 부담" 측정 프로토콜 (파일럿 버전)

정의: **발표 하나를 분석하기 위해 사용자가 직접 확보·전달해야 하는 맥락의 양과 그에 드는 행동.**

| 지표 | 측정법 |
|---|---|
| 행동 수 | 업로드, 붙여넣기, 타이핑한 메시지, 파일을 찾는 클릭, 탭 전환 수. KLM(Card, Moran, Newell 1980) 연산자 단위로 세기 [snippet] |
| 사용자가 공급한 맥락량 | 붙여넣거나 타이핑한 문자 수와 토큰 수 (클립보드 텍스트를 tokenizer로 측정) |
| 만족할 때까지의 턴 수 | "이 정도면 쓸 만하다"고 할 때까지 주고받은 메시지 수 |
| 시간 | 과제 시작부터 첫 만족 출력까지 |
| (선택) 주관적 부담 | NASA-TLX 축약형 (PaperWeaver는 신체 부담을 뺀 5문항 7점판 사용) [opened] |

공정성 핵심 [추론]: ChatGPT Projects(프로젝트 지시문, 파일, 메모리)나 NotebookLM 노트북을 쓰면 **프로필 입력은 한 번으로 상각**된다. 그래서 다음 두 가지를 모두 보고한다.
- **첫 번째 발표 부담**과 **n번째 발표 부담**
- **"모범 설정 범용 AI"**(프로젝트에 프로필을 미리 넣은 조건)와의 비교

차이가 남는 곳은 덱 확보·업로드, 슬라이드 노트 옮기기, 발표 간 전환 비용일 가능성이 크다. 먼저 분석적 추정(팀이 수행한 KLM식 walkthrough)을 하고, 4–6명을 관찰해 검증한다. 비전문가는 프롬프트를 체계적으로 설계하지 못하고 즉흥적으로 시도한다는 연구 (Zamfirescu-Pereira et al., CHI'23)는 B0가 실사용보다 이상적인 상한이라는 주장의 근거가 된다 [snippet].

### 4.6 한계 서술 예시 (보고서용 문안)

> "본 파일럿은 N명의 프로필 소유자와 M개의 덱으로 수행한 실현 가능성 연구로, 효과 크기 추정이나 가설 검정을 목적으로 하지 않는다 (Leon et al., 2011). 평가자가 자신의 프로필에 대한 산출물을 평가했으므로 결과는 '해당 연구자에게의 유용성'을 반영하며, 아이디어의 과학적 타당성이나 독창성을 뜻하지 않는다. 실행 전 평가는 실행 후 결과와 다를 수 있다 (Si et al., 2025). 모든 API 조건은 동일 모델 스냅샷(…, 호출일 …)을 사용했으나 LLM 출력의 비결정성 때문에 조건별로 k회 생성하고 사전에 지정한 샘플을 평가했다. 소비자 UI 조건은 숨겨진 system prompt, 파일 파서, 모델 버전이 달라 차이의 원인을 특정할 수 없다."

---

## 5. 유사 시스템: 연구자 맥락과 논문·발표를 연결하는 도구

| 시스템 | 출처 | 사용자 맥락 → 대상 | 평가 | 우리와의 거리 |
|---|---|---|---|---|
| **PaperWeaver** | CHI'24 (Lee, Kang, Latzke, Kim, Bragg, Chang, Siangliulue) | 사용자가 모은 논문에서 관심사를 추론 → 추천 논문을 aspect 요약과 논문 간 설명으로 맥락화 | N=15 within, 역균형, 정보량을 맞춘 baseline. 관련성 이해 6.07 vs 3.80 (p=.0013). 전문가 사실 오류 판정: aspect 요약 8%, 논문 간 설명 20%에 오류 1–2개. α .41–.55 | **가장 가까움.** "내 맥락과의 관련성 설명 + 사실 정확도 별도 측정" 구조가 같음. 대상이 논문이지 발표 덱은 아님 [opened] |
| **Synergi** | UIST'23 (Kang, Wu, Chang, Kittur) | 사용자가 하이라이트한 seed + 인용 그래프 + LLM → 연구 스레드 개요 | N=12 within + GPT-4 단독 조건, 블라인드 전문가 2명 | **baseline 설계의 모범** (2.2절) [opened] |
| **CiteSee** | CHI'23 (Chang et al.) | 사용자의 출판·읽기·저장 이력 → 본문 인용 강조 | 실험실 N=10 (baseline 3개: 인용수, 선형 읽기, SPECTER 유사도), 현장 배포 N=6 | 개인 이력 기반 개인화 [opened] |
| **IdeaSynth** | CHI'25 (Pu, Feng, Grossman) | 아이디어 facet → 문헌 기반 피드백 | N=20 within + 현장 N=7. 자기평가 specificity와 relevance 포함 | 아이디어 구체화 [opened] |
| **Scideator** | arXiv 2409.14634 (Radensky, …, Hope, Weld) | 논문 facet 재조합 → 아이디어 + novelty checker | N=22 within, 같은 LLM baseline | 아이디어 생성. novelty checker의 효과가 제한적이었다는 점이 우리 "novelty 판단 금지" 원칙을 뒷받침 [opened] |
| **CoQuest** | CHI'24 (Liu et al.) | LLM agent와 연구 질문 공동 생성 | N=20 within, 참가자가 RQ를 직접 평가 | [opened] |
| **ResearchAgent** | NAACL'25 (Baek et al.) | 핵심 논문 + 학술 그래프 → 문제, 방법, 실험 | 본인 논문 기반 아이디어를 본인이 평가 | 평가 설계 참고 [opened] |
| **DiscipLink** | UIST'24 (Zheng et al.) | 연구자의 학제 간 질문 → 분야별 탐색 질문과 논문 | within-subject 비교 + 숙련 연구자 7명 사례 연구 | [snippet] |
| **PersonaFlow** | ACM (DOI 10.1145/3715336.3735789, 2025) | LLM으로 시뮬레이션한 전문가 페르소나 → 아이디어 피드백 | 사용자 연구 | [snippet] |
| **Relatedly** | CHI'23 | 여러 논문의 related work 섹션 → 문헌 탐색 | N=15 within | [snippet] |
| **Threddy / ComLittee / ScholarPhi / Paper Plain** | UIST'22 / CHI'23 / CHI'21 / TOCHI 2023 | 개인 스레드, 개인이 고른 저자 위원회, 용어 정의, 의료 논문 평이화 | 각각 사용자 연구 | 읽기 보조. 개인 연구 문제와의 연결은 약함 [snippet] |
| **Semantic Reader Project** | arXiv 2303.14334 | 위 계열 프로토타입 10개를 묶은 프로젝트, 참가자 300명 이상의 사용성 연구 | — | 배경 [opened] |
| **Scholar Inbox** | arXiv 2504.08385 | 사용자 평점 → 개인화 논문 추천 | 사용자 평점 80만 건 데이터셋 + 사용자 연구 | 추천은 있지만 아이디어 생성은 없음 [opened] |
| **Arxiv/Paper Copilot** | EMNLP'24 Demo | 사용자 프로필 + 과거 질의 → 개인화 학술 보조 | — | [snippet] |
| **Confer** | CSCW'16 Companion | 학회 참석자가 표시한 논문 → 일정 및 만날 사람 추천 | 로그와 설문. 17개 학회 배포 | **학회 맥락의 선행 시스템**. LLM 이전 [snippet] |
| **OpenScholar / PaperQA2** | arXiv 2411.14199 / 2409.13740 | 문헌 retrieval → 인용 포함 종합 | 전문가 평가 | 근거 인용 평가 방법 참고 [opened] |
| **NotebookLM(Gemini Notebook), ChatGPT/Claude Projects, Elicit** | 공식 문서 | 업로드한 소스 기반 답변과 인용 / 프로젝트 파일·지시문·메모리 / 체계적 문헌고찰 | — | **실질 경쟁자이자 B2 후보**. Elicit은 [snippet] |

**포지셔닝 문장 제안 [추론]**: "기존 연구는 (a) 사용자의 논문 컬렉션과 추천 논문을 연결하거나 (PaperWeaver, CiteSee), (b) 문헌에서 아이디어를 생성한다 (Scideator, IdeaSynth, ResearchAgent). Conference Lab은 **현장 발표의 슬라이드 단위 자료**와 **참석자의 현재 연구 문제·노트**를 결합하고, 슬라이드 인용으로 검증할 수 있는 연결을 만든다는 점에서 다르다." 단, "그런 시스템이 없다"고 단정하지 말고 "검색한 범위(ACM/arXiv, 2021–2026)에서 찾지 못했다"고 쓴다.

---

## 6. 중간 보고까지의 실행 계획 (예시)

1. **1주차**: 파이프라인과 프롬프트를 동결한다. 프로필 6–8명 모집 (본인이 프로필을 작성하고 관심 덱 3개를 고름). 덱 텍스트를 추출해 슬라이드 ID를 붙이고 토큰 수를 측정한다. B0/B1 프롬프트를 확정하고 부록용으로 원문을 보관한다.
2. **2주차**: 조건마다 k=3회 생성 (모델 ID, 날짜, temperature 기록). 블라인드 카드 패킷을 만들고, fact 근거성을 2인이 판정한다 (가이드 보정 후 κ 계산).
3. **3주차**: 프로필 주인 평가 (쌍대 + 1–5점, 30–45분). B2 및 부담 측정 walkthrough. 분석.
4. **보고서용 worked example**: 프로필 1명 × 덱 1개에 대해 B0, B1, Ours 출력을 나란히 보여 준다. 각 fact 옆에 "인용 슬라이드 → 지지 여부"를 표시하고, 아이디어마다 R/S/F/U/G 점수와 평가자 코멘트를 붙인다. 교수님이 요구한 "구체적 분석·아이디어 예시"를 이것으로 충족한다.

---

## 7. 위험 요소

1. **B1 ≈ Ours** (덱 1개에서는 가능성이 높음): 차별점을 근거성, 부담, 재탐색, 교차 덱으로 재정의해야 한다. 이것을 미리 가설로 써 두면 결과가 어느 쪽이든 정직한 보고가 된다.
2. **NotebookLM의 근거성**: 소스 기반 답변과 인용을 기본 제공하므로 "범용 AI는 인용을 못 한다"는 주장은 성립하지 않는다. 비교할 지점은 슬라이드 단위 인용의 세밀도와 정확도, 그리고 프로필 결합이다.
3. **평가자 편향**: 팀원이 평가자이거나 평가자가 형식으로 조건을 알아챌 수 있다. 외부 평가자를 주 분석으로 쓰고, 형식을 통일한다.
4. **표본이 작음**: 유의성 대신 CI를 쓴다. 덱 3개 × 프로필 6–8명으로는 일반화할 수 없다.
5. **모델·UI 변화**: 호출 날짜와 스냅샷을 기록한다. 소비자 UI 결과는 재현 불가라고 명시한다.
6. **텍스트 추출 손실**: 도표나 이미지 중심 슬라이드는 텍스트 추출에서 정보를 잃는다. 다만 MMLongBench-Doc에서는 OCR 텍스트를 받은 LLM이 대부분의 LVLM보다 나았다. 이미지 의존 슬라이드 비율을 함께 보고한다.
7. **실행 전 평가의 한계**: 높게 평가된 아이디어가 실행 후 나빠질 수 있다 (ideation-execution gap). 그래서 "유용성"을 "검토할 가치" 수준으로만 주장한다.

---

## 8. 출처

### RAG vs LC, 장문 문맥
- [opened] Li, Z. et al. 2024. Retrieval Augmented Generation or Long-Context LLMs? EMNLP 2024 Industry. https://arxiv.org/abs/2407.16833 · https://arxiv.org/html/2407.16833v2
- [opened] Li, K. et al. 2025. LaRA. https://arxiv.org/abs/2502.09977 · https://arxiv.org/html/2502.09977v2 · [snippet] ICML 2025: https://proceedings.mlr.press/v267/li25dv.html
- [opened] Li, X., Cao, Y., Ma, Y., Sun, A. 2024/25. Long Context vs. RAG for LLMs: An Evaluation and Revisits. https://arxiv.org/abs/2501.01880
- [opened] Xu, P. et al. 2024. Retrieval meets Long Context LLMs. ICLR 2024. https://arxiv.org/abs/2310.03025
- [opened] Liu, N. F. et al. Lost in the Middle. TACL. https://arxiv.org/abs/2307.03172
- [opened] Jin, B. et al. 2024. Long-Context LLMs Meet RAG. https://arxiv.org/abs/2410.05983
- [snippet] Yu, T. et al. 2024. In Defense of RAG in the Era of Long-Context LMs. https://arxiv.org/abs/2409.01666
- [opened] Modarressi, A. et al. 2025. NoLiMa. https://huggingface.co/papers/2502.05167 · [snippet] https://proceedings.mlr.press/v267/modarressi25a.html
- [opened] Du, Y. et al. 2025. Context Length Alone Hurts LLM Performance Despite Perfect Retrieval. Findings of EMNLP 2025. https://arxiv.org/abs/2510.05381
- [snippet] Hong, Troynikov, Huber 2025. Context Rot (Chroma). https://research.trychroma.com/context-rot
- [opened] Ma, Y. et al. 2024. MMLongBench-Doc. NeurIPS 2024 D&B. https://arxiv.org/abs/2407.01523
- [snippet] Tanaka, R. et al. 2023. SlideVQA. AAAI 2023. https://arxiv.org/abs/2301.04883

### Baseline, 재현성, 소비자 UI
- [opened] Anthropic. System prompts release notes ("These system prompt updates do not apply to the Claude API"). https://platform.claude.com/docs/en/release-notes/system-prompts
- [opened] Claude Help Center. RAG for Projects. https://support.claude.com/en/articles/11473015-retrieval-augmented-generation-rag-for-projects
- [opened, r.jina.ai 리더 경유. 직접 접근은 403] OpenAI Help. File Uploads FAQ. https://help.openai.com/en/articles/8555545-file-uploads-faq
- [opened, r.jina.ai 리더 경유] OpenAI Help. Projects in ChatGPT. https://help.openai.com/en/articles/10169521-projects-in-chatgpt
- [opened] Google NotebookLM (Gemini Notebook) FAQ. https://support.google.com/notebooklm/answer/16269187?hl=en
- [opened] Atil, B. et al. Non-Determinism of "Deterministic" LLM Settings. https://arxiv.org/abs/2408.04667
- [opened] He, H. (Thinking Machines) 2025-09-10. Defeating Nondeterminism in LLM Inference. https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/
- [opened] Chen, L., Zaharia, M., Zou, J. 2023. How is ChatGPT's behavior changing over time? https://arxiv.org/abs/2307.09009
- [opened] Sclar, M. et al. 2024. Quantifying LMs' Sensitivity to Spurious Features in Prompt Design. ICLR 2024. https://arxiv.org/abs/2310.11324
- [opened] Tam, Z. R. et al. 2024. Let Me Speak Freely? https://arxiv.org/abs/2408.02442
- [snippet] Rogers, A. et al. 2023. Closed AI Models Make Bad Baselines. https://towardsdatascience.com/closed-ai-models-make-bad-baselines-4bf6e47c9e6a/
- [opened] Pang, R. Y. et al. 2025. Understanding the LLM-ification of CHI. CHI'25. https://arxiv.org/abs/2501.12557
- [opened] Asai, A. et al. OpenScholar. https://arxiv.org/abs/2411.14199 · [snippet] Nature 2026 게재 보도: https://www.infodocket.com/2026/02/04/research-paper-synthesizing-scientific-literature-with-retrieval-augmented-language-models/
- [opened] Skarlinski, M. et al. 2024. PaperQA2. https://arxiv.org/abs/2409.13740

### 근거성·인용 평가
- [opened] Liu, N. F., Zhang, T., Liang, P. 2023. Evaluating Verifiability in Generative Search Engines. Findings of EMNLP 2023. https://arxiv.org/abs/2304.09848
- [opened] Gao, T. et al. 2023. Enabling LLMs to Generate Text with Citations (ALCE). EMNLP 2023. https://arxiv.org/abs/2305.14627

### 아이디어 생성·평가
- [opened] Si, C., Yang, D., Hashimoto, T. 2024. Can LLMs Generate Novel Research Ideas? https://arxiv.org/abs/2409.04109 · https://arxiv.org/html/2409.04109v1 (ICLR 2025는 [snippet])
- [opened] Si, C., Hashimoto, T., Yang, D. 2025. The Ideation-Execution Gap. https://arxiv.org/abs/2506.20803
- [opened] Baek, J. et al. ResearchAgent. NAACL 2025. https://arxiv.org/abs/2404.07738 · https://arxiv.org/html/2404.07738v2
- [opened] Wang, Q. et al. SciMON. ACL 2024. https://arxiv.org/abs/2305.14259
- [opened] Radensky, M. et al. Scideator. https://arxiv.org/abs/2409.14634 · https://arxiv.org/html/2409.14634
- [opened] Li, L. et al. Chain of Ideas. https://arxiv.org/abs/2410.13185 · https://arxiv.org/html/2410.13185v5 · [snippet] Findings of EMNLP 2025: https://aclanthology.org/2025.findings-emnlp.477.pdf
- [opened] Guo, S. et al. IdeaBench. https://arxiv.org/abs/2411.02429
- [snippet] LigBench. https://arxiv.org/abs/2608.13136
- [opened] Zheng, L. et al. 2023. Judging LLM-as-a-Judge. https://arxiv.org/abs/2306.05685
- [opened] Panickssery, A., Bowman, S., Feng, S. 2024. LLM Evaluators Recognize and Favor Their Own Generations. https://arxiv.org/abs/2404.13076

### HCI 시스템
- [opened] Lee, Y. et al. PaperWeaver. CHI'24. https://arxiv.org/abs/2403.02939 · https://arxiv.org/html/2403.02939v1
- [opened] Kang, H. B. et al. Synergi. UIST'23. https://arxiv.org/abs/2308.07517 (PDF 본문 확인)
- [opened] Chang, J. C. et al. CiteSee. CHI'23. https://arxiv.org/abs/2302.07302
- [opened] Pu, K., Feng, K. J. K., Grossman, T. IdeaSynth. CHI'25. https://arxiv.org/abs/2410.04025
- [opened] Liu, Y. et al. CoQuest. CHI'24. https://arxiv.org/abs/2310.06155
- [snippet] Zheng, C. et al. DiscipLink. UIST'24. https://arxiv.org/abs/2408.00447
- [snippet] PersonaFlow. https://dl.acm.org/doi/10.1145/3715336.3735789
- [snippet] Relatedly. CHI'23. https://arxiv.org/abs/2302.06754
- [snippet] Threddy. UIST'22. https://arxiv.org/abs/2208.03455
- [snippet] ComLittee. CHI'23. https://arxiv.org/abs/2302.06780
- [snippet] ScholarPhi. CHI'21. https://arxiv.org/abs/2009.14237
- [snippet] Paper Plain. TOCHI 2023. https://arxiv.org/abs/2203.00130
- [opened] Lo, K. et al. The Semantic Reader Project. https://arxiv.org/abs/2303.14334
- [opened] Flicke, M. et al. Scholar Inbox. https://arxiv.org/abs/2504.08385
- [snippet] Lin, G. et al. Arxiv/Paper Copilot. EMNLP 2024 Demo. https://aclanthology.org/2024.emnlp-demo.13
- [snippet] Zhang, A. X., Bhardwaj, A., Karger, D. Confer. CSCW'16 Companion. https://doi.org/10.1145/2818052.2874340

### 방법론
- [snippet] Caine, K. 2016. Local Standards for Sample Size at CHI. CHI'16. https://dblp1.uni-trier.de/rec/conf/chi/Caine16.html
- [snippet] van der Lee, C. et al. 2021. Human evaluation of automatically generated text. Computer Speech & Language 67. https://research.tilburguniversity.edu/en/publications/human-evaluation-of-automatically-generated-text-current-trends-a/
- [snippet] Kiritchenko, S., Mohammad, S. 2017. Best-Worst Scaling More Reliable than Rating Scales. ACL 2017. https://aclanthology.org/P17-2074/
- [snippet] Leon, A. C., Davis, L. L., Kraemer, H. C. 2011. The role and interpretation of pilot studies in clinical research. J Psychiatr Res 45(5). https://pmc.ncbi.nlm.nih.gov/articles/PMC3081994
- [snippet] Card, S., Moran, T., Newell, A. 1980. The Keystroke-Level Model. CACM.
- [snippet] Zamfirescu-Pereira, J. D. et al. 2023. Why Johnny Can't Prompt. CHI'23. https://doi.org/10.1145/3544548.3581388
