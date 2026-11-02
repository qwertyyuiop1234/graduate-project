# Conference Lab — A. 슬라이드 추출 + 검색(Retrieval) 조사 보고서

- 작성일: 2026-11-02
- 범위: ① PDF/PPTX 슬라이드 단위 텍스트 추출, ② 그림·표 중심 슬라이드 처리(OCR vs VLM), ③ OCR 없는 시각 검색(ColPali 계열), ④ 한/영 혼합 프로필 질의용 임베딩·리랭커, ⑤ PostgreSQL 하이브리드 검색, ⑥ 청크 단위, ⑦ 중간보고 전 추천 스택과 비교 실험 계획
- 표기 규칙
  - **[opened]**: 페이지·논문·소스코드를 직접 열어 확인함
  - **[snippet]**: 검색 결과 요약에서만 확인함. 원문 미확인
  - **[measured]**: 이번 조사에서 공개 슬라이드로 직접 측정함(스크립트 경로는 부록 A)
  - **[derived]**: 확인된 수치로 계산한 값
  - **[background]**: 배경지식. 이번 조사에서 원문을 다시 열지 않음
- 메타데이터 출처: 버전, 라이선스, 최근 활동은 2026-11-02에 GitHub API, PyPI JSON API, Hugging Face API에서 직접 조회함 [opened].

---

## 0. 핵심 결론 (TL;DR)

1. **추출 기본선은 "슬라이드 = 페이지 = 증거 단위"로 둔다.**
   - PDF는 PyMuPDF 텍스트 레이어와 페이지 PNG 렌더링을 쓴다.
   - PPTX는 python-pptx로 도형, 그룹, 표, 차트 데이터, 발표자 노트를 읽는다.
   - 텍스트가 적은 슬라이드에만 OCR을 추가한다.
   - 그림·차트는 VLM 설명을 만들되, **"파생 텍스트(derived)"로 따로 저장**한다.
   - 공개 학회 슬라이드는 대부분 PDF다. USENIX도 발표자에게 PDF 제출을 요구한다 [opened]. 따라서 PPTX 발표자 노트는 보조 기능으로 본다.
2. **문헌상 슬라이드 검색 품질은 다음 순서다.**
   - 시각 검색(ColPali 계열) ≥ VLM 캡션 + 하이브리드 텍스트 검색 > OCR 텍스트 + BM25.
   - 슬라이드 전용 비교 연구(CIKM 2025)에서 SlideVQA nDCG@10 결과 [opened]:
     - OCR + BM25: 54.3
     - ColPali: 82.7
     - Gemma3 캡션 + 하이브리드 + BGE 리랭크: 83.9
   - 즉 **텍스트 파이프라인도 캡션과 리랭커를 붙이면 시각 검색과 비슷해진다.**
3. **"사실은 슬라이드 텍스트로 검증되어야 한다"는 요구 때문에 텍스트 표현은 어차피 필요하다.**
   - 시각 검색(ColPali·ColQwen)은 검색 단계의 추가 신호(ablation)로만 둔다.
   - 메인 파이프라인은 텍스트 기반으로 한다.
4. **임베딩 기본선은 BAAI/bge-m3 (MIT, 568M)로 한다.**
   - dense와 sparse 벡터가 한 번의 forward로 나온다. sparse는 pgvector `sparsevec`에 그대로 저장할 수 있다.
   - 비교 후보:
     - Qwen3-Embedding-0.6B (Apache-2.0, MMTEB 64.33 vs bge-m3 59.56) [opened]
     - KURE-v1 (bge-m3 한국어 파인튜닝, MIT) [opened]
     - 2026-03 공개된 microsoft/harrier-oss-v1-0.6b (MIT, 자체 보고 MTEB v2 69.0) [opened]
   - 리랭커는 Qwen3-Reranker-0.6B와 bge-reranker-v2-m3를 비교한다. Qwen3 자체 보고 MMTEB-R은 66.36 vs 58.36이다 [opened].
5. **"PostgreSQL only"는 이 규모(수백~수천 슬라이드)에서 현실적이다.**
   - pgvector는 인덱스 없이 정확 검색(perfect recall)이 기본이다 [opened].
   - 한국어 형태소 분석은 기본 FTS에 없다 [opened]. 앱 측 형태소 분석(Kiwi)이나 bge-m3 sparse로 보완한다.
   - 융합은 RRF로 한다.
   - ColPali 멀티벡터는 pgvector만으로는 MaxSim 연산자가 없다. VectorChord 확장(AGPLv3/ELv2)이나 Python 측 계산이 필요하다 [opened].
6. **가장 큰 위험은 세 가지다.**
   - (a) 한국어 문제 서술 ↔ 영어 슬라이드의 교차언어 매칭
   - (b) 그림 속 정보의 OCR 잡음과 VLM 설명의 환각
   - (c) 평가셋이 작아 생기는 분산
   - ACL/EMNLP 2024–2025 논문 40편 표본에서 ACL Anthology에 슬라이드 첨부가 있는 논문은 **0편**이었다 [measured]. NLP 덱 수집 경로를 따로 확보해야 한다.

---

## 1. 슬라이드 텍스트 추출 (PDF/PPTX)

### 1.1 도구 현황 (2026-11 기준)

| 도구 | 입력 | 코드 라이선스 | 최신 릴리스 (PyPI) | 슬라이드 관점 특징 | 근거 |
|---|---|---|---|---|---|
| **PyMuPDF** (+pymupdf4llm) | PDF (+이미지) | **AGPL-3.0 또는 Artifex 상용** 이중 라이선스 | pymupdf 2.0 (2026-10-19), pymupdf4llm 2.0 | 페이지별 words/blocks와 bbox를 빠르게 추출함. 페이지 PNG 렌더링을 지원함. pymupdf4llm은 GPU 없이 레이아웃 분석을 하고 `page_chunks`로 페이지별 box(class: text/picture/table/title 등)를 돌려줌. OCR은 Tesseract 연동(`get_textpage_ocr`)으로 함 | [opened] PyPI, GitHub API, pymupdf4llm docs. OCR API는 [snippet] |
| **python-pptx** | PPTX | MIT | 1.0.2 (2024-08-07). 이후 릴리스 없음 | 도형, 그룹, 표, 차트, 노트를 API로 읽음. `slide.has_notes_slide`로 확인한 뒤 `notes_slide.notes_text_frame`을 읽음. `notes_slide`에 접근하면 노트 슬라이드가 **생성되므로** 먼저 `has_notes_slide`로 확인해야 함 | [opened] PyPI, notes 문서 |
| **Docling** (IBM → LF AI & Data) | PDF, PPTX, DOCX, HTML, 이미지 등 | MIT. 모델은 각자 라이선스 | 2.145.0 (2026-10-29) | PPTX 백엔드(python-pptx 기반)는 텍스트, 표, 그림, 리스트, 그룹, **차트를 표로 재구성**하고, **발표자 노트를 NOTES 레이어**로 추출함. PPTX 내부 그림은 OCR하지 않음(소스에 OCR 경로 없음). PDF 파이프라인은 OCR 엔진(EasyOCR, Tesseract, RapidOCR, OcrMac, Nemotron. Auto 모드는 macOS에서 OcrMac 우선)과 `do_picture_description`(기본 False, 기본 VLM은 SmolVLM 프리셋)을 지원함 | [opened] GitHub README, `mspowerpoint_backend.py`·`pipeline_options.py` 소스 |
| **Marker** (Datalab) | PDF, 이미지, PPTX, DOCX 등 | 코드 Apache-2.0. **모델 가중치는 수정된 OpenRAIL-M**(연구, 개인, 매출·투자 $5M 미만 무료) | marker-pdf 2.1.0 (2026-10-29) | OCR은 Surya(VLM). `--use_llm`이면 표 병합과 이미지 설명 대체를 함. olmOCR-bench 자체 보고: balanced 76.0, MinerU 72.7, Docling 50.3. GPU는 vLLM+Docker, CPU는 llama.cpp | [opened] GitHub |
| **MinerU** (OpenDataLab) | PDF, 이미지, PPT/PPTX, DOCX 등 | **MinerU Open Source License**(Apache-2.0 + 추가조건: MAU 1억 또는 월매출 $20M 초과 시 상용 라이선스 필요, 온라인 서비스 제공 시 MinerU 사용 표시 의무) | 4.1.3 (2026-10-30) | flash/basic/standard/advanced 4단계. CPU로도 동작함(basic은 약 2GB RAM). Office 문서는 flash 단계에서 로컬 파싱 | [opened] GitHub, LICENSE.md |
| **Unstructured** (OSS) | PDF, PPTX 등 | Apache-2.0 | 0.27.36 (2026-10-30) | `partition_pptx`는 python-pptx 기반임. **차트는 버림**(소스 주석 "otherwise ditch it, this would include charts"). 그림은 플러그인 파티셔너에 위임함. 노트는 `include_slide_notes=True`일 때만 추출함 | [opened] `partition/pptx.py` 소스 |
| **LlamaParse** (LlamaIndex) | 다수 | 클라우드 API(SDK만 MIT) | `llama-cloud-services`는 **deprecated**(2026-05-01까지 유지). 후속 SDK는 `llama-cloud>=1.0` | 페이지당 크레딧: Fast 1 / Cost-effective 3 / Agentic 10 / Agentic Plus 45. $1.25 / 1,000 크레딧. 문서가 외부 서버로 나감 | [opened] GitHub, 가격 페이지 |

시사점은 다음과 같다.

- 2명 팀 + "LLM API 하나 고정" 조건에서 **LlamaParse는 외부 유료 의존성이 하나 더 생긴다.** 비교군으로만 쓰거나 쓰지 않는다.
- Docling은 MIT이고 PDF와 PPTX를 같은 데이터 모델(DoclingDocument, 페이지 provenance 포함)로 처리한다. 그래서 **"원스톱 파서" 비교군으로 가장 적합하다.**
- PyMuPDF는 AGPL이다. 학교 과제나 오픈소스 공개라면 문제가 없다. 비공개 상용화를 하려면 pypdfium2(BSD/Apache, 5.14.0) 같은 대안이 있다 [opened PyPI].

### 1.2 슬라이드에서 알려진 실패 모드

| 실패 모드 | 내용 | 근거 |
|---|---|---|
| 그림 속 텍스트 | PDF 텍스트 레이어나 python-pptx는 이미지 안 글자를 읽지 못함. Unstructured는 그림을 플러그인에 넘기고, Docling PPTX 백엔드는 그림을 OCR하지 않음 | [opened] 소스코드 |
| 차트 | PPTX 네이티브 차트는 데이터가 XML에 있어 Docling이 표로 재구성함. Unstructured는 버림. PDF로 내보낸 차트는 벡터 도형이나 이미지일 뿐이라 축 라벨 일부만 텍스트로 남음 | [opened] 소스. PDF 쪽은 [measured] §1.3 |
| SmartArt | python-pptx는 SmartArt 다이어그램 파트를 파싱하지 않는 것으로 알려짐. 상용 라이브러리(Aspose, Spire)는 노드 단위로 읽음. **이번 조사에서 python-pptx 1.0.2 동작은 직접 검증하지 않음** | [snippet] |
| 그룹 도형 | 그룹 자체에는 text frame이 없으므로 `group.shapes`를 재귀 순회해야 함. Docling과 Unstructured는 그룹 좌표 변환까지 처리함 | [snippet] python-pptx 문서. [opened] Docling·Unstructured 소스 |
| 머리글/바닥글 반복 | 발표 제목이나 학회명("ICLR 2025"), 쪽번호가 매 슬라이드 텍스트에 섞임. BM25 점수를 왜곡하므로 제거해야 함 | [measured] §1.3 |
| 읽기 순서 | 다이어그램 라벨이 좌표순으로 흩어져 의미 없는 토큰 열이 됨(예: "Candidate pool: { 5, 2, 6, 7, 3, 4, 1 } \| 3 \| 4 \| …") | [measured] |
| 발표자 노트 | PDF에는 노트가 없음. 공개 학회 덱은 PDF가 대부분(USENIX OSDI '25는 발표자에게 PDF 제출 요구) | [opened] USENIX 발표자 안내 |
| 숨김 슬라이드 | Docling은 `show="0"` 슬라이드를 INVISIBLE 레이어로 보냄. 기본 export에서 빠짐 | [opened] 소스 |

### 1.3 직접 측정: 공개 학회 덱 5개, 152장 [measured]

대상 덱은 다음과 같다. 스크립트는 부록 A에 있다.

- OSDI '25 4개: PipeThreader, graph-based vector search on SSD(guo), Quake, WLB-LLM
- ICLR 2025 VisRAG 발표 슬라이드 1개

| 덱 | 장수 | 텍스트레이어 단어/장 (중앙값) | <15단어 슬라이드 | 래스터 이미지 포함 장 |
|---|---|---|---|---|
| cheng (PipeThreader) | 19 | 56 | 1 (5%) | 14 |
| guo (vector search) | 47 | 57 | 0 (0%) | 47 |
| mohoney (Quake) | 38 | 48 | 7 (18%) | 7 |
| VisRAG (ICLR'25) | 10 | 50 | 0 (0%) | 7 |
| wang-zheng (WLB-LLM) | 38 | 23 | 4 (11%) | 18 |
| **합계** | **152** | — | **12 (7.9%)** | **93 (61%)** |

텍스트가 15단어 미만인 12장에 Tesseract(eng, 200dpi)를 돌린 결과는 다음과 같다.

- **코드 스크린샷**: PipeThreader p15는 텍스트레이어 10단어 → OCR 62단어로 늘었고, FlashAttention 코드가 복원되었다. **결과 그래프**: WLB-LLM p36은 4단어 → 43단어로 늘었다. 두 경우 모두 OCR로 얻는 정보가 크다.
- 그래프 OCR에는 잡음이 많았다. 예: "Plain-4D KCN Fixed-4D HZ WLB-LLM | = o 0.0 64K 128K … oOo =".
- 다이어그램 슬라이드(Quake p11·p20)는 새로 얻는 단어가 거의 없고 잡음만 늘었다("ton te eee").
- 해석:
  - 대부분의 학회 PDF 덱은 텍스트 레이어가 있다. **텍스트 레이어가 1차 소스로 충분하다.**
  - 다만 **결과 차트, 코드 스크린샷, 아키텍처 그림의 핵심 정보는 이미지 안에 있다.** 이런 장에는 OCR이나 VLM 설명이 필요하다.
  - OCR 출력은 "검증용 원문"으로 쓰기에는 잡음이 커서 **source 플래그를 달아 분리 저장**해야 한다.
- 한계: 표본이 5개 덱으로 작고 모두 영어다. 래스터 이미지 개수에는 로고·배경 이미지도 포함된다(guo는 47장 모두 이미지 포함).

### 1.4 권장 (추출)

- **PDF**: PyMuPDF로 페이지별 `words`/`blocks`(bbox 포함)를 뽑고, PNG를 150–200dpi로 렌더링한다(UI 표시와 VLM 입력에 같이 쓴다). 반복 머리글·쪽번호는 덱 내 빈도로 제거한다.
- **PPTX**: python-pptx로 도형을 재귀 순회한다(그룹, 표, `chart.plots`의 카테고리·시리즈 이름, 노트). 같은 파일을 LibreOffice로 PDF 변환해 PNG와 페이지 번호를 맞춘다.
  - Docling PPTX 백엔드는 차트 표 재구성과 노트 추출을 이미 구현했으므로 **그대로 써도 된다** [opened 소스].
- **저학습 비용 비교군**: 같은 덱을 Docling(MIT)으로도 처리해 "자체 파이프라인 vs Docling"을 E1 실험에 넣는다.
- **슬라이드 레코드에 필드별 출처를 남긴다.**
  - `title`, `body_text`(text layer/pptx), `notes_text`, `table_md`, `chart_data`, `ocr_text`, `vlm_desc`, `image_path`, `bbox[]`
  - 각 필드에 `source ∈ {text_layer, pptx_xml, notes, ocr, vlm}`를 기록한다.
  - 이 구조가 §3.5의 검증 규칙과 교수님 피드백("슬라이드별로 어떻게 추출되는지")을 보여 주는 근거 자료가 된다.

---

## 2. 그림·표 중심 슬라이드: OCR vs VLM 설명

### 2.1 OCR 엔진 현황

| 엔진 | 라이선스 | 최신 | 한국어 | 비고 | 근거 |
|---|---|---|---|---|---|
| Tesseract (+pytesseract) | Apache-2.0 | GitHub 활동 2026-10, pytesseract 0.3.13 | kor 언어팩 있음 [background] | PyMuPDF가 내장 호출함(tessdata 필요). 페이지 OCR은 일반 추출보다 약 1,000배 느림 | [opened] GitHub API. PyMuPDF 문서 내용은 [snippet] |
| PaddleOCR | Apache-2.0 | 3.7.0 (2026-06-11): PP-OCRv6. PaddleOCR-VL-1.6 (2026-05) | PP-OCRv5 다국어 109개 언어. `korean_PP-OCRv5_mobile_rec` 자체 보고 88.0%(이전 세대 23.0%) | PaddleOCR-VL(0.9B)은 OmniDocBench v1.6 96.3% 자체 보고 | [opened] GitHub. 한국어 정확도는 [snippet] |
| EasyOCR | Apache-2.0 | 1.7.2 (2024-09) | 지원 [background] | 릴리스가 정체됨 | [opened] PyPI |
| RapidOCR | Apache-2.0 | 3.10.0 (2026-10) | — | ONNX 기반 PaddleOCR 모델 런타임. Docling 옵션으로 있음 | [opened] PyPI, Docling 소스 |
| Surya (Datalab) | 코드 Apache-2.0, 가중치 수정 OpenRAIL-M | 0.23.0 (2026-10-29), Surya 2.5 | 한국어 77.9%(Datalab 내부 91개 언어 벤치) | 약 689M VLM. 레이아웃, 표, 수식. H100에서 4.5 page/s | [opened] GitHub |
| VLM 기반 OCR/파서 (MinerU2.5, PaddleOCR-VL, dots.ocr, Gemini 등) | 각자 | — | — | OmniDocBench v1.6 리더보드 상위는 모두 VLM 계열(OXR-1.0 97.03, PaddleOCR-VL-1.6 96.34, MinerU2.5-Pro 95.75). Marker는 78.44 | [opened] OmniDocBench README |

### 2.2 근거: 슬라이드에서 OCR vs VLM 텍스트화

1. **OmniDocBench (CVPR 2025) 슬라이드(PPT2PDF, 133쪽) 텍스트 edit distance** (낮을수록 좋음) [opened 논문 Table 3]
   - Qwen2-VL-72B 0.061, InternVL2-76B 0.098, MinerU 0.124, GPT-4o 0.163, Mathpix 0.22, GOT-OCR 0.222, Marker 0.34, Nougat 0.958
   - → **슬라이드에서는 대형 VLM이 파이프라인 OCR보다 정확**했다. 2024년 말 버전 기준이다.
2. **"What's the Best Way to Retrieve Slides?" (Giouroukis et al., CIKM 2025)**: SlideVQA 2,215 질의와 LPM(강의 슬라이드)으로 평가했다 [opened].
   - nDCG@10 (SlideVQA / LPM):
     - BM25 on Tesseract OCR: 54.3 / 55.9
     - ColPali(visual): 82.7 / 66.7
     - ColPali + Jina 리랭커: 86.9 / 73.6
     - Gemma3-27B **캡션** + BM25·dense 하이브리드 + BGE 리랭커: **83.9** (R@10 90.6)
     - LPM 최고 캡션 방식: 70.4
   - 저장 용량: ColPali 12.90GB, 캡션 BM25 0.04GB, 캡션 dense 4.21GB (SlideVQA, 52k+ 슬라이드)
   - 리랭커 지연: BGE 약 7.4s/질의, Jina 14.24s, MiniLM 0.09–0.23s
   - 저자 권고는 다음과 같다.
     - 정확도 최우선: ColPali + 리랭커
     - 균형: 캡션 하이브리드 + BGE
     - 제약이 큰 환경: "BM25 on quality captions"
   - 노트는 사용하지 않았다.
3. **VisRAG (ICLR 2025)** SlideVQA 검색 MRR@10 [opened]
   - BM25(OCR, PaddleOCR) 86.78, NV-Embed-v2(OCR) 92.49, MiniCPM(Captioner, out-of-domain) 81.01, ColPali 93.99, VisRAG-Ret 90.09/91.85
   - → **좋은 OCR 텍스트 + 강한 텍스트 임베더가 슬라이드에서 시각 검색과 거의 같은 수준**이었다.
   - 생성(Table 3, 같은 검색기, SlideVQA):
     - GPT-4o 텍스트 입력: 47.12 / 51.08 / 49.28
     - GPT-4o 이미지 입력: 54.86 / 58.45 / 60.97
     - 세 값은 검색 페이지 수 설정별 결과다. 표의 top-k 표기는 각주와 겹쳐 정확한 k 값은 원문에서 다시 확인해야 한다.
   - → **답 생성 단계에서는 이미지를 보여 주는 쪽이 유리**했다.
4. **MMDocIR (EMNLP 2025)** 페이지 검색, 10개 도메인 평균 [opened]
   - 텍스트 검색기 입력을 OCR 텍스트에서 **VLM 생성 텍스트로 바꾸면 R@1이 약 5–6점** 오른다(BGE 35.7 → 40.6, E5 35.0 → 40.8).
   - 같은 조건에서 ColPali(이미지)는 R@1 53.0이었다.
5. **ViDoRe V3 (ACL 2026)** [opened]
   - 텍스트 검색기는 NeMo Retriever 추출 Markdown을 썼다.
   - 각주: "Chunking within pages or providing image descriptions did not improve our results."
   - → VLM 설명이 **항상** 도움이 되지는 않는다. 추출 품질이 이미 좋으면 효과가 작다.
6. **OHRBench ("OCR Hinders RAG", ICCV 2025)**: 슬라이드 도메인은 없다 [opened].
   - 최고 OCR(Qwen2.5-VL-72B)도 정답 텍스트 대비 검색 59.2 vs 70.0, 종합 F1 31.1 vs 36.1(약 14% 하락)이었다.
   - 의미 잡음(semantic noise)이 일관되게 성능을 깎았다.
   - edit distance가 RAG 성능과 항상 비례하지는 않았다.
7. **UniDoc-Bench (Salesforce, 2025)**: 완성도(top-20) [opened]
   - 텍스트+이미지 융합 68.4%, 텍스트만 65.3%, 공동 멀티모달 임베딩 64.1%, 이미지만 54.5%
   - → "이미지만으로 충분"은 아니었다.

### 2.3 결론 (2번 질문)

- **검색용**:
  - 텍스트 레이어 + 저텍스트 장 OCR + 그림 장 VLM 설명을 합쳐 텍스트 하나로 색인하는 것이 비용 대비 효과가 가장 좋다(CIKM 2025, MMDocIR).
  - VLM 설명은 고정한 상용 LLM의 vision 입력으로 생성할 수 있다. 실험 동안 모델을 고정한다는 조건과도 맞는다.
- **생성용**:
  - 그림이 핵심인 슬라이드는 PNG를 LLM에 같이 넣으면 정확도가 오른다(VisRAG Table 3, ViDoRe V3 Table 3: 어려운 질의에서 이미지 컨텍스트 54.5 vs 텍스트 51.7) [opened].
- **검증용**:
  - OCR과 VLM 설명은 "원문"이 아니다. §3.5의 등급 규칙을 적용한다.

---

## 3. OCR 없는 시각 문서 검색 (ColPali / ColQwen / ViDoRe / VisRAG / M3DocRAG)

### 3.1 모델과 벤치마크

- **ColPali (ICLR 2025)**: PaliGemma-3B 기반이다. 페이지 하나를 약 1,030개의 128차원 패치 벡터로 표현하는 late interaction(MaxSim) 방식이다 [opened 논문].
  - ViDoRe v1 nDCG@5 평균:
    - ColPali 81.3
    - 텍스트 파이프라인 최고치(Unstructured + Claude-3 Sonnet 캡션 + BGE-M3) 67.0
    - Unstructured + OCR + BM25 65.5
  - 색인 시간: ColPali 0.39s/page vs Unstructured 파이프라인 7.22s/page(캡션만 3.71s)
  - 저장: **257.5KB/page**(fp16) vs BGE-M3 8.60KB/page
  - pool factor 3 토큰 풀링 → 벡터 66.7% 감소, 성능 97.8% 유지
- **ColQwen2.5-v0.2**: Qwen2.5-VL-3B 기반, 최대 768 패치 × 128차원이다 [opened].
  - 어댑터는 MIT, **백본은 Qwen Research License**다.
  - 모델 카드에 "multi-vector… may need extra engineering to work with vector search frameworks"라고 적혀 있다.
- **ViDoRe V3 (arXiv 2601.08620, ACL 2026)**: 10개 코퍼스, 약 26k 페이지, 3,099 질의, 6개 질의 언어 [opened].
  - 슬라이드 포함 코퍼스: FDA Reports, French Physics Lectures, French Energy
  - 매크로 평균 nDCG@10: 최고 시각(ColEmbed-3B-v2) 59.8 vs 최고 텍스트(Qwen3-Embedding-8B) 51.0
  - **슬라이드 비중이 큰 코퍼스에서는 격차가 작다.**

    | 코퍼스 | ColEmbed-3B-v2 | ColQwen2.5 | ColPali | Qwen3-Emb-8B (텍스트) | Qwen3-Emb-0.6B | BGE-M3 | BM25S |
    |---|---|---|---|---|---|---|---|
    | Physics (강의 슬라이드) | 47.0 | 45.9 | 41.7 | **45.6** | 43.3 | 35.9 | 14.8 |
    | Pharma (슬라이드+책) | 66.0 | 57.9 | 53.1 | 59.2 | 50.6 | 52.0 | 27.3 |
    | Energy (보고서+슬라이드) | 64.9 | 59.7 | 47.1 | 58.9 | 51.3 | 49.8 | 21.9 |

  - **리랭킹**: 텍스트 파이프라인(Jina-v4 + zerank-2)이 50.4 → **63.6**(+13.2)으로 전체 최고였다. 시각 리랭커(jina-reranker-m0)는 +0.2에 그쳤다.
  - **하이브리드**: 시각 top-5와 텍스트 top-5를 합치면 F1@10이 30.2로, 시각만(27.8)이나 텍스트만(25.0)보다 높았다.
  - 주의: 질의가 6개 언어로 번역되어 있어 **교차언어 질의가 BM25를 크게 불리하게** 만든다. 단일 언어 점수가 2–3점 더 높았다.
  - 데이터셋은 HF에 CC-BY-4.0으로 공개되어 있다(예: `vidore/vidore_v3_physics`) [opened HF API]. 외부 검증용 벤치로 쓸 수 있다.
- **VisRAG (ICLR 2025)**: VLM 검색기와 VLM 생성기를 쓰며, 텍스트 RAG 대비 end-to-end **20–40% 향상**을 보고했다(6개 데이터셋 평균) [opened 초록]. SlideVQA 수치는 §2.2에 있다.
- **M3DocRAG (2024)**: ColPali 검색 + Qwen2-VL 생성 구조다. 3,000+ PDF(40k+ 페이지) 오픈도메인 벤치 M3DocVQA를 만들었다. 텍스트 RAG보다 시각 의존 질문에서 우세하다고 보고했다 [snippet. 수치 미확인].
- **단일벡터 멀티모달 임베딩 (pgvector 친화적)**: Qwen3-VL-Embedding-2B(Apache-2.0, 2026-01)는 텍스트·이미지·스크린샷을 같은 공간에 넣는다 [opened].
  - MRL로 64–2048차원을 고를 수 있다.
  - MMEB-V2 VisDoc 79.2(8B는 82.4)를 자체 보고했다.
  - 단일벡터라 pgvector에 그대로 들어간다. 단 `vector` 인덱스 한도가 2,000차원이므로 1024로 줄이거나 `halfvec`을 쓴다.

### 3.2 소규모 프로젝트 비용

이번 프로토타입은 20개 덱 × 약 35장 ≈ 700장으로 잡는다.

- **ColPali 저장**: 700 × 257.5KB ≈ **180MB** [derived]. 학회 하나 규모(300 발표 × 35장 ≈ 10,500장)로 늘려도 약 2.7GB다 [derived].
  - ColQwen2.5는 최대 768 × 128 × 2B ≈ 192KB/page다 [derived].
  - 풀링이나 Light-ColPali 방식을 쓰면 메모리를 약 11–12% 수준으로 줄일 수 있다는 보고가 있다 [snippet].
- **GPU**: 3B 모델은 bf16 가중치만 약 6GB다 [derived: 3B × 2B]. 색인에는 GPU나 Apple MPS가 사실상 필요하다.
  - 질의 인코딩도 같은 3B 모델을 써야 하므로 **서빙 시 GPU 상주**가 필요하다. CPU만 있는 FastAPI 서버에는 부담이 된다.
  - 더 작은 대안으로 ColSmol-256M(MIT)이 있다 [opened HF API].
- **PostgreSQL 적합성**:
  - pgvector 자체에는 MaxSim(late interaction) 연산자가 없다. README에 multi-vector 언급이 없다 [opened].
  - 선택지는 네 가지다.
    1. **VectorChord**(pgvector 호환 확장, **AGPLv3/ELv2 이중 라이선스**): `vector(128)[]` 컬럼, `vchordrq (… vector_maxsim_ops)` 인덱스, `@#` MaxSim 연산자를 제공한다. v0.3.0부터 지원한다 [opened 문서].
    2. 패치 벡터를 행으로 저장하고 SQL `GROUP BY`로 MaxSim을 계산한다(소규모라면 가능) [derived 설계].
    3. Python에서 NumPy로 MaxSim을 계산한다. 700장 × 768 벡터 정도는 메모리에 다 올라간다 [derived].
    4. MUVERA(NeurIPS 2024)로 멀티벡터를 고정길이 단일벡터(FDE)로 바꿔 pgvector에 넣는다 [snippet].
  - 별도 벡터DB 없이도 가능하지만 **복잡도가 늘어난다.**

### 3.3 "사실은 슬라이드 TEXT로 검증" 요구와의 충돌

- 시각 검색은 **페이지(이미지)** 를 돌려준다. 거기서 나온 "사실"을 문자열·NLI로 검증하려면 결국 그 페이지의 텍스트 표현이 필요하다.
- ViDoRe V3에서도 VLM의 **시각 grounding**(근거 bbox 표시)은 F1 0.089(Qwen3-VL-30B-A3B), 0.065(Gemini 3 Pro)로, 사람 간 일치도 0.602에 크게 못 미쳤다 [opened].
- → "이미지 영역을 근거로 인용"하는 방식은 아직 신뢰하기 어렵다.
- **결론**: 메인 경로는 텍스트 검색 + 텍스트 검증으로 한다. 시각 검색은 (a) 텍스트가 적은 슬라이드의 재현율 보완 신호로 RRF에 추가하는 ablation과 (b) 생성 시 PNG 첨부 수준으로 쓴다.

---

## 4. 텍스트 임베딩·리랭커 선택 (짧은 한/영 혼합 질의 ↔ 조각난 영어 슬라이드 텍스트)

### 4.1 후보 비교

| 모델 | 크기 | 차원 | 최대 길이 | 라이선스 | 근거 수치 | 메모 |
|---|---|---|---|---|---|---|
| **BAAI/bge-m3** | 568M | 1024 | 8192 | MIT | MIRACL 평균 nDCG@10: Dense 69.2 / Sparse 53.9 / Multi-vec 70.5 / Dense+Sparse 70.4 / All 71.5. **ko**: Dense 69.9, All 72.1, BM25 37.1. MKQA 교차언어 R@100: Dense 75.1 vs Sparse 45.3 vs BM25 39.9 | dense+sparse+colbert를 한 모델에서 얻음. **sparse → pgvector `sparsevec`** [opened 논문·카드] |
| **Qwen/Qwen3-Embedding-0.6B** | 0.6B | 32–1024 (MRL) | 32K | Apache-2.0 | MMTEB Mean(Task) 64.33. 같은 표에서 mE5-large-instruct 63.22, bge-m3 59.56, 4B 69.45, 8B 70.58 (2025-05-24 리더보드 기준) | 질의 instruction 사용 시 1–5% 향상. instruction은 영어로 쓰도록 권장 [opened] |
| intfloat/multilingual-e5-large-instruct | 560M | 1024 | 512 [background] | MIT | MMTEB 63.22 (위 표) | 성숙한 기준선 [opened HF API] |
| **nlpai-lab/KURE-v1** | 568M (bge-m3 파인튜닝) | 1024 | 8192 | MIT | 한국어 8개 검색셋 평균 NDCG@10: 0.6947 vs dragonkue/BGE-m3-ko 0.6875 vs bge-m3 0.6872 vs mE5-large 0.6637 | 한국어 이득이 작음(+0.8점). 영어 성능은 보고하지 않음 [opened] |
| dragonkue/BGE-m3-ko | 568M | 1024 | 8192 | Apache-2.0 | 위 표 참조 | [opened HF API] |
| **microsoft/harrier-oss-v1-0.6b** (2026-03) | 0.6B | 1024 | 32K | MIT | 자체 보고 MTEB v2(multilingual) 69.0. 270m은 66.5, 27b는 74.3 | 질의 프롬프트 필수("otherwise you will see a performance degradation"). 다른 모델과 같은 표에서 비교된 것은 아님 [opened] |
| google/embeddinggemma-300m | 303M | 768 (MRL 128–768) | 2048 | Gemma 약관 | MMTEB v2 Mean(Task) 61.15 | fp16 미지원(fp32·bf16 사용) [opened] |
| jinaai/jina-embeddings-v5-text-small | 596M | — | — | **CC-BY-NC-4.0** | — | 비상업 라이선스 [opened HF API] |

- 리더보드 동향: 서드파티 블로그들은 2026년 MMTEB 다국어 1위로 harrier-oss-v1-27b(74.3)를 꼽는다. 이어서 Octen-Embedding-8B, Qwen3-Embedding-8B, llama-embed-nemotron-8b 등이 거론된다 [snippet]. 공식 리더보드 스냅샷은 동적 페이지라 직접 확인하지 못했다.
- **CPU 가능성**: 0.6B급 모델은 fp32 가중치가 약 2.4GB다 [derived]. 700장 × 약 100–300토큰을 한 번 색인하는 작업은 CPU로도 충분히 가능한 규모다. 다만 처리 속도는 측정해서 보고해야 하며, 여기서 수치를 추정하지 않는다.

### 4.2 이 프로젝트 특유의 문제와 판단

1. **교차언어**: 프로필의 "현재 문제"는 한국어 문장이고 슬라이드는 영어다.
   - 어휘 매칭(BM25, sparse)은 교차언어에서 약하다. bge-m3 MKQA 결과에서 Dense 75.1 vs Sparse 45.3 vs BM25 39.9였다 [opened].
   - ViDoRe V3에서도 교차언어 질의는 단일 언어 대비 2–3점 낮았다 [opened].
   - → **dense 채널이 필수**다. 추가로 고정한 LLM으로 프로필을 영어 검색 질의로 정규화(번역 + 키워드 확장)하는 질의 뷰를 하나 더 만든다. 이것은 실험 E3에서 비교한다.
2. **신조어·고유명사**: "skillagent", "skill schema" 같은 사용자 고유 용어는 임베딩 공간에서 의미가 불명확할 수 있다. 영어 키워드(kv cache, inference optimization, GPU programming)가 실제 매칭을 이끌 가능성이 높다 [reasoning]. → 키워드 전용 질의 뷰로 BM25·sparse 채널을 둔다.
3. **슬라이드 텍스트는 짧고 조각나 있다**(중앙값 23–57단어 [measured]). 덱 제목, 초록, 섹션 제목을 앞에 붙이는 "contextual" 전처리가 도움이 될 가능성이 있다. 근거는 §6에 있다.

### 4.3 리랭커

| 모델 | 크기 | 라이선스 | 자체 보고 (top-100 of Qwen3-Emb-0.6B 재정렬) |
|---|---|---|---|
| **Qwen3-Reranker-0.6B** | 0.6B | Apache-2.0 | MTEB-R 65.80 / CMTEB-R 71.31 / MMTEB-R 66.36 / MLDR 67.28 |
| Qwen3-Reranker-4B | 4B | Apache-2.0 | MMTEB-R 72.74 |
| **bge-reranker-v2-m3** | 568M | Apache-2.0 | MTEB-R 57.03 / MMTEB-R 58.36 / MLDR 59.51 |
| jina-reranker-v3 / -m0 | 0.6B / 2.4B | **CC-BY-NC-4.0** | — |
| mxbai-rerank-base-v2 | 0.5B | Apache-2.0 | — |

- 근거: [opened] Qwen3-Reranker 카드, [opened] HF API 라이선스
- 슬라이드에서 리랭커 효과: CIKM 2025에서 캡션 하이브리드 + BGE 리랭커가 최고 수준(83.9)이었고, ViDoRe V3 텍스트 파이프라인은 +13.2점이었다 [opened].
- **지연 비용**: CIKM 설정에서 BGE 리랭커는 질의당 약 7.4초였다 [opened]. 이 프로젝트는 질의가 "프로필 1개 × 발표 1개"(한 덱의 수십 장)라서 후보가 작다. 지연은 측정해서 보고한다.

---

## 5. 하이브리드 검색과 PostgreSQL

### 5.1 PostgreSQL FTS의 한계

- **BM25가 아니다.** PostgreSQL 18 문서에 따르면 `ts_rank`와 `ts_rank_cd`는 빈도, 근접도, 구조(A–D 가중치)만 쓰고 "**do not use any global information**"이다 [opened]. 즉 IDF가 없다.
- **한국어 파서·사전이 없다.** PostgreSQL은 아시아 언어 FTS를 기본 지원하지 않는다 [opened PGroonga 문서].
  - `simple` 구성은 공백·구두점 단위로 자르므로 "캐시를"과 "캐시"가 매칭되지 않는다 [reasoning].
- `plainto_tsquery`는 모든 단어를 AND로 묶는다. 프로필 키워드 5개를 모두 포함한 슬라이드는 드물다 → `to_tsquery`로 OR(`|`)를 구성해야 한다 [background].

### 5.2 한국어·BM25 옵션 (모두 Postgres 확장. 별도 검색엔진 아님)

| 옵션 | 방식 | 라이선스 | 상태 | 근거 |
|---|---|---|---|---|
| **앱 측 형태소 분석 + `simple` tsvector** | Python에서 Kiwi(kiwipiepy 0.24.1, Apache-2.0)로 형태소를 분리한 뒤 공백으로 이어 `to_tsvector('simple', …)`에 넣음 | — | 추가 확장 없음 | [opened PyPI] + [derived 설계] |
| **bge-m3 sparse → `sparsevec`** | XLM-R 토크나이저 기반 학습형 lexical weight. pgvector `sparsevec` 최대 차원 1e9, 저장 16,000 nnz, HNSW 인덱스 1,000 nnz | PostgreSQL License (pgvector) | pgvector 0.8.7 | [opened] README·`sparsevec.h` |
| pg_bigm | 2-gram, GIN 기반, crash-safe | — | 활동 2026-08 | [opened] PGroonga 비교 문서, GitHub API |
| PGroonga | 가변 N-gram, 알파벳은 단어 단위. 일본어 위키 벤치에서 pg_bigm보다 대부분 빠름(예: 65ms vs 2.8s). 인덱스는 약 2.3배 큼. crash-safe 아님(REINDEX 필요) | — | 활동 2026-10 | [opened] (벤더 문서) |
| textsearch_ko | mecab-ko + mecab-ko-dic 기반 한국어 FTS 파서 | BSD-2-Clause | 마지막 push 2025-01 | [opened GitHub API] |
| ParadeDB pg_search | Tantivy BM25. `pdb.lindera(korean)`(KoDic) 토크나이저 | **AGPL-3.0** | 활발 | [opened] 문서, GitHub API |
| timescale pg_textsearch | BM25 인덱스(v1.x), PG 17/18. 토큰화는 PG text search config 사용(한국어 언급 없음) | PostgreSQL License | v1.5.1 | [opened] |
| VectorChord-bm25 | BM25 + pg_tokenizer. "We currently have only tested against English" | AGPLv3/ELv2 | — | [opened] |

### 5.3 pgvector 기능 요약 [opened README]

- 타입별 한도:

  | 타입 | 인덱스 가능 한도 | 저장 한도 |
  |---|---|---|
  | `vector` | 2,000차원 | 16,000차원 |
  | `halfvec` | 4,000차원 | — |
  | `bit` | 64,000차원 | — |
  | `sparsevec` | HNSW 1,000 nnz | 16,000 nnz |

- 인덱스: HNSW(L2, IP, cosine, L1, Hamming, Jaccard), IVFFlat
- 0.8.0부터 필터와 함께 쓰는 iterative index scan을 지원한다.
- **기본은 정확 최근접 탐색(perfect recall)** 이다. 1만 행 이하에서는 인덱스 없이도 충분하다 [derived 판단].
- README의 Hybrid Search 절은 FTS와 함께 쓰고 **RRF나 cross-encoder로 결합**하는 예제를 링크한다.

### 5.4 판단: "PostgreSQL only"는 현실적인가?

**예.** 이 규모(덱 10–20개, 최종 수백 발표)라면 다음 조합으로 별도 벡터DB나 검색엔진 없이 충분하다.

1. pgvector dense(`halfvec(1024)`)
2. lexical 채널: (a) Kiwi 전처리 `simple` tsvector, (b) bge-m3 `sparsevec` 둘 중 하나 또는 둘 다
3. SQL 또는 Python에서 RRF 융합
4. Python 측 cross-encoder 리랭크

`ts_rank`에 IDF가 없다는 점은 실험에서 "PG FTS vs Python BM25(bm25s 0.3.16)"로 직접 확인할 수 있다 [opened PyPI]. 차이가 크면 pg_textsearch(PostgreSQL License) 도입을 검토한다.

RRF 스케치는 아래와 같다. k=60은 Cormack et al. 2009의 관례값이다 [background].

```sql
WITH dense AS (
  SELECT id, row_number() OVER (ORDER BY emb <=> :q_emb) AS r
  FROM slides WHERE talk_id = ANY(:talks)
  ORDER BY emb <=> :q_emb LIMIT 50),
lex AS (
  SELECT id, row_number() OVER (ORDER BY ts_rank_cd(tsv, q) DESC) AS r
  FROM slides, to_tsquery('simple', :or_query) q   -- 'kv & cache | inference | 캐시 ...'
  WHERE talk_id = ANY(:talks) AND tsv @@ q
  ORDER BY ts_rank_cd(tsv, q) DESC LIMIT 50),
sparse AS (
  SELECT id, row_number() OVER (ORDER BY sp <#> :q_sparse) AS r   -- inner product
  FROM slides WHERE talk_id = ANY(:talks)
  ORDER BY sp <#> :q_sparse LIMIT 50)
SELECT id, SUM(1.0 / (60 + r)) AS rrf
FROM (SELECT * FROM dense UNION ALL SELECT * FROM lex UNION ALL SELECT * FROM sparse) t
GROUP BY id ORDER BY rrf DESC LIMIT 20;
```

---

## 6. 청크 단위

| 근거 | 내용 | 표기 |
|---|---|---|
| NVIDIA 청킹 연구 (2025-06-18) | 5개 데이터셋에서 **페이지 단위가 평균 정확도 최고(0.648, 표준편차 0.107 최소)**. 토큰 단위는 0.603–0.645. 권고: "Start with page-level chunking as your default" | [opened] |
| ViDoRe V3 | "Chunking within pages … did not improve our results." 페이지보다 작게 자르는 것이 도움이 안 됨 | [opened] |
| CIKM 2025 슬라이드 검색 | 평가 단위가 슬라이드 1장. 캡션도 슬라이드 단위 | [opened] |
| Anthropic Contextual Retrieval (2024-09) | 청크마다 문서 맥락 50–100토큰을 앞에 붙였을 때 top-20 실패율 감소: 임베딩만 −35%, +contextual BM25 −49%, +리랭크 −67% | [opened] |
| 슬라이드 생성 연구 (arXiv 2502.15412) | 이웃 슬라이드를 빼면 생성 품질이 하락함(ROUGE-1 28.40 → 26.79). 검색이 아닌 생성 과제 | [snippet] |
| 슬라이드 검색에서 "이웃 슬라이드 병합 vs 단일 슬라이드"를 직접 비교한 연구 | **찾지 못함** | — |

권장 설계는 다음과 같다.

- **인용·검증 단위 = 슬라이드 1장**(`slide_id = talk_id:page_no`)으로 둔다. 근거 ID가 UI의 슬라이드 뷰어 및 노트와 1:1로 대응해야 하기 때문이다.
- **검색용 텍스트 = 맥락 접두어 + 슬라이드 본문**으로 만든다.
  - 맥락 접두어: 덱 제목, 가장 가까운 앞쪽 섹션 제목 슬라이드, 슬라이드 제목
  - 슬라이드 본문: body, OCR, VLM 설명
  - 이 방식은 Contextual Retrieval의 저비용 변형이며, LLM 호출 없이 메타데이터만으로 만든다.
- **생성 시 컨텍스트**: 검색된 슬라이드 ±1장을 같이 넣되, 인용은 각 슬라이드 ID로 하게 한다.
- 실험 E4에서 비교할 조건: 단일 슬라이드 / +맥락 접두어 / ±1 윈도 병합(검색 단위로 사용).

---

## 7. 추천 스택 (2인 팀, 중간보고까지 몇 주)

### 7.1 파이프라인

```
[수집] 공개 덱 PDF (USENIX OSDI'25: 슬라이드 공개 31개 발표 [measured], ICLR 등 virtual site Slides PDF)
   │      ※ ACL Anthology 2024–25 표본 40편 중 슬라이드 첨부 0편 [measured] → NLP 덱은 저자 페이지 등에서 확보
   ▼
[추출] PDF: PyMuPDF words/blocks + PNG(150–200dpi) ─┐
       PPTX: python-pptx(재귀, 표, 차트, 노트) + LibreOffice→PDF→PNG
       저텍스트(<15–20단어) 또는 그림 비중 큰 장 → OCR(Tesseract 또는 PaddleOCR; 한국어 덱은 PaddleOCR 시험)
       그림·차트·코드 장 → 고정 LLM(vision)으로 "보이는 글자 그대로 전사 + 그림 설명" (vlm_desc, source=vlm)
       비교군: Docling 같은 덱 처리
   ▼
[저장] PostgreSQL: talks / slides(id, talk_id, page_no, title, body, notes, ocr_text, vlm_desc,
        search_text, tsv tsvector, emb halfvec(1024), sp sparsevec(250002), image_path, field_sources jsonb)
   ▼
[질의] 프로필 → 질의 뷰 3개: q_kw(영어 키워드), q_raw(주제+문제 원문, KO/EN), q_en(LLM 영어 정규화)
   ▼
[검색] 발표 내 슬라이드: dense(bge-m3) + lexical(tsv 또는 sparse) → RRF → 리랭커(Qwen3-Reranker-0.6B 또는 bge-reranker-v2-m3) → top-k
   ▼
[생성·검증] (B 파트 범위) 슬라이드 ID 인용 JSON → 인용 슬라이드의 body/notes/ocr에서 근거 문장 매칭;
            vlm_desc에만 근거가 있으면 "그림 해석(약한 근거)" 등급, 없으면 "근거 부족"
```

### 7.2 검증 텍스트 등급 (요구사항 "사실은 슬라이드 텍스트로 검증"과의 정합)

| 등급 | 출처 | 사실(facts) 근거로 허용 여부 |
|---|---|---|
| T1 원문 | PDF 텍스트 레이어, PPTX XML 텍스트, 표, 차트 데이터, 발표자 노트 | 허용 |
| T2 기계 판독 | OCR 결과 | 허용. UI에 "OCR" 표시 |
| T3 파생 | VLM 설명 | facts가 아닌 "해석·아이디어" 근거로만 쓰거나 "약한 근거"로 표시 |

### 7.3 중간보고용 비교 실험 (ablation)

**평가셋 구축** (1주 이내 가능한 규모):

- 덱 15개(약 500장) × 프로필 5개(테스트 프로필 포함, 한/영 혼합 2개 이상)로 구성한다.
- 각 (프로필, 발표) 쌍에서 모든 시스템의 top-10을 합친 풀(TREC식 pooling)에 대해 두 명이 0/1/2 관련도를 라벨링한다. Cohen's κ를 보고한다.
- 외부 검증으로 ViDoRe V3 physics(슬라이드, CC-BY-4.0)의 영어 질의 일부에서 같은 파이프라인을 돌린다. 논문 수치(Qwen3-0.6B 43.3, BGE-M3 35.9)와 비교해 구현이 맞는지 확인한다.

| ID | 비교 | 지표 | 기대·근거 |
|---|---|---|---|
| E1 추출 | (a) 텍스트 레이어만 (b) + OCR (c) + VLM 설명 (d) Docling | 슬라이드 50장 수작업 전사 대비 단어 재현율. 하류 nDCG@5, Recall@10. 슬라이드당 비용·시간 | MMDocIR(VLM 텍스트 > OCR), CIKM(캡션 효과), ViDoRe V3(설명 효과 없음)이 엇갈리므로 직접 측정할 가치가 있음 |
| E2 검색기 | BM25(PG FTS) / bm25s / bge-m3 dense / bge-m3 sparse / Qwen3-Emb-0.6B / KURE-v1 / mE5-large-instruct / (harrier-0.6b) / 하이브리드 RRF / +리랭커 2종 | nDCG@5·10, Recall@10, MRR, 질의 지연 | bge-m3 논문(D+S > D)과 CIKM·ViDoRe(리랭커 효과)를 재현하는지 확인 |
| E3 질의 구성 | q_kw / q_raw / q_en / 3개 RRF | 같은 지표 | 교차언어 약점 정량화 |
| E4 청크 | 슬라이드 / +맥락 접두어 / ±1 병합 | 같은 지표 + 생성 근거 정확도 | NVIDIA, Anthropic 결과의 슬라이드판 |
| E5 (선택) 시각 | ColQwen2.5 또는 Qwen3-VL-Embedding-2B를 RRF에 추가 | 저텍스트 슬라이드 부분집합의 Recall | ViDoRe V3 하이브리드 이득(F1@10 27.8 → 30.2) 재현 여부 |

- 평가 도구: `ranx` 0.3.21(지표와 RRF 융합 내장) 또는 `pytrec-eval-terrier` 0.5.11 [opened PyPI]
- **교수님 피드백 대응 산출물**: 슬라이드 한 장을 끝까지 따라가는 예시 그림 하나를 만든다.
  - PNG → 추출 JSON(필드별 source) → 프로필별 dense/lexical/RRF 순위와 점수 → 근거로 쓰인 문장 하이라이트 → 생성 JSON의 slide_id 인용 → 검증 결과

### 7.4 일정 예시 (4주)

1. **1주차**: 덱 수집(OSDI'25 LLM·시스템 발표 + ICLR 등 + 한국어 덱 2–3개), 추출기와 슬라이드 JSONL·PNG 생성, E1용 50장 전사
2. **2주차**: PG 스키마, dense/lexical/RRF, 프로필 질의 뷰 3개, 평가 풀 라벨링
3. **3주차**: E1–E4 실행과 표·그래프 작성, 리랭커 추가
4. **4주차**: 생성·인용 검증 연결(B 파트), 끝까지 따라가는 예시 그림, 중간보고서

---

## 8. 위험 요소와 열린 질문

1. **교차언어 품질**: 한국어 문제 서술 ↔ 영어 슬라이드. 공개 벤치(MKQA, ViDoRe)는 영어·불어·다국어 질의 중심이다. **한국어 질의 → 영어 슬라이드 근거는 찾지 못했다.** E3로 직접 측정해야 한다.
2. **그림 정보**: OCR 잡음이 크고 VLM 설명은 환각 위험이 있다. ViDoRe V3에서도 이미지 콘텐츠 nDCG가 텍스트보다 약 10점 낮았다(49.3 vs 59.3) [opened]. 인용 등급(§7.2)으로 완화한다.
3. **평가셋 규모**: 프로필 5개 × 덱 15개로는 분산이 크다. 질의별 결과와 부트스트랩 신뢰구간을 보고하고, 풀링 편향을 언급한다.
4. **라이선스**:
   - PyMuPDF는 AGPL이다.
   - Marker·Surya 가중치는 수정 OpenRAIL-M, MinerU는 추가조건 라이선스다.
   - Jina v5·리랭커는 CC-BY-NC다.
   - VectorChord는 AGPL/ELv2, ParadeDB는 AGPL, ColQwen2.5 백본은 Qwen Research License다.
   - 졸업 프로젝트(비상업)에서는 대부분 문제없다. 서비스화할 때 재검토한다.
5. **데이터 수집·저작권**: USENIX는 동의서를 받아 슬라이드를 공개한다 [opened]. 앱에서 재호스팅하기보다 원 링크와 캐시 정책을 명시하는 편이 안전하다. ACL/EMNLP 최근 덱은 Anthology에서 구하기 어렵다 [measured].
6. **문헌 수치의 출처 편향**: harrier, Surya, PaddleOCR 한국어 88.0%, PGroonga 속도, Marker 벤치는 **벤더 자체 보고**다.
7. **python-pptx 유지보수**: 마지막 릴리스가 2024-08이다. 안정적이지만 SmartArt 등 미지원 영역이 있다. Docling PPTX 백엔드가 그 위에서 보강되어 있어 대안이 된다.
8. **미확인 항목**:
   - VisRAG Table 3의 top-k 표기
   - M3DocRAG의 텍스트 RAG 대비 정확한 수치
   - python-pptx SmartArt 동작
   - PyMuPDF `get_textpage_ocr` 세부 동작(공식 문서 페이지가 404여서 2차 출처만 확인)

---

## 부록 A. 직접 측정 재현

- 스크립트:
  - `/private/tmp/claude-501/-Users-seunghyunlee-Library-Mobile-Documents-com-apple-CloudDocs-computer-science-3-2/7d51369e-b725-438e-b228-3e6218a7621d/scratchpad/scripts/slide_stats.py` (PyMuPDF 페이지별 단어 수, 이미지, 벡터 도형 수)
  - `/private/tmp/claude-501/-Users-seunghyunlee-Library-Mobile-Documents-com-apple-CloudDocs-computer-science-3-2/7d51369e-b725-438e-b228-3e6218a7621d/scratchpad/scripts/ocr_low_text.py` (15단어 미만 장을 200dpi로 렌더링한 뒤 Tesseract eng 적용)
- 데이터: `/private/tmp/claude-501/-Users-seunghyunlee-Library-Mobile-Documents-com-apple-CloudDocs-computer-science-3-2/7d51369e-b725-438e-b228-3e6218a7621d/scratchpad/dl_decks/`
  - OSDI'25 슬라이드: `osdi25_slides_cheng_yu.pdf`, `…guo_hao.pdf`, `…mohoney_jason.pdf`, `…wang_zheng.pdf`
  - ICLR'25 VisRAG 슬라이드
- 환경: PyMuPDF 1.28.0, Tesseract (Homebrew), python-pptx 1.0.2
- ACL Anthology 표본:
  - 2024·2025 ACL long과 EMNLP main에서 각 10편(ID 1, 7, 13, 25, 40, 60, 80, 110, 150, 220), 총 40편을 확인했다.
  - `attachments/<id>.Presentation.pdf` 형태의 링크를 찾았고, 탐지 방식은 W18-2504(슬라이드 있음)로 먼저 검증했다.
  - 결과: Presentation 0편. 첨부는 software 1편, checklist 10편뿐이었다.
- OSDI '25 technical sessions 페이지: 고유 presentation 링크 53개 중 슬라이드 아이콘이 붙은 발표는 31개였다.

## Sources

추출·파서·OCR
- PyMuPDF / pymupdf4llm docs — https://pymupdf.readthedocs.io/en/latest/pymupdf4llm/index.html , https://pymupdf.readthedocs.io/en/latest/pymupdf4llm/api.html [opened]
- PyMuPDF OCR recipe (2nd-hand) — https://pymupdf.readthedocs.io/en/latest/recipes-ocr.html [snippet]
- python-pptx notes — https://python-pptx.readthedocs.io/en/latest/user/notes.html [opened]
- Docling — https://github.com/docling-project/docling ; source `docling/backend/mspowerpoint_backend.py`, `docling/datamodel/pipeline_options.py` (main, 2026-11-02) [opened]
- Marker — https://github.com/datalab-to/marker [opened]
- Surya — https://github.com/datalab-to/surya [opened]
- MinerU — https://github.com/opendatalab/MinerU ; https://github.com/opendatalab/MinerU/blob/master/LICENSE.md [opened]
- Unstructured `partition/pptx.py` — https://github.com/Unstructured-IO/unstructured/blob/main/unstructured/partition/pptx.py [opened]
- LlamaParse SDK deprecation — https://github.com/run-llama/llama_cloud_services [opened]; pricing — https://developers.llamaindex.ai/python/cloud/general/pricing [opened]
- PaddleOCR — https://github.com/PaddlePaddle/PaddleOCR [opened]; Korean PP-OCRv5 — https://huggingface.co/PaddlePaddle/korean_PP-OCRv5_mobile_rec [snippet]
- OmniDocBench — https://github.com/opendatalab/OmniDocBench [opened]; paper https://arxiv.org/html/2412.07626v2 [opened]
- OHRBench (OCR Hinders RAG, ICCV 2025) — https://arxiv.org/html/2412.02592v2 [opened]
- Mixedbread "The Hidden Ceiling" — https://mixedbread.com/blog/the-hidden-ceiling [snippet]

슬라이드·시각 문서 검색
- Giouroukis et al., "What's the Best Way to Retrieve Slides?" CIKM 2025 — https://arxiv.org/html/2509.15211v1 [opened]
- ViDoRe V3 — https://arxiv.org/html/2601.08620v1 [opened]; datasets https://huggingface.co/datasets/vidore/vidore_v3_physics [opened API]
- ColPali — https://arxiv.org/html/2407.01449v6 [opened]
- ColQwen2.5-v0.2 — https://huggingface.co/vidore/colqwen2.5-v0.2 [opened]
- VisRAG (ICLR 2025) — https://arxiv.org/html/2410.10594v2 [opened]
- M3DocRAG — https://arxiv.org/abs/2411.04952 [snippet]
- MMDocIR (EMNLP 2025) — https://arxiv.org/html/2501.08828v2 [opened]
- UniDoc-Bench — https://arxiv.org/html/2510.03663v2 [opened]
- Light-ColPali / patch reduction — https://arxiv.org/html/2506.04997v1 [snippet]
- MUVERA — https://arxiv.org/abs/2405.19504 [snippet]
- Qwen3-VL-Embedding-2B — https://huggingface.co/Qwen/Qwen3-VL-Embedding-2B [opened]
- mteb/VisRAGRetSlideVQA dataset — https://huggingface.co/datasets/mteb/VisRAGRetSlideVQA [opened API]

임베딩·리랭커
- bge-m3 card — https://huggingface.co/BAAI/bge-m3 [opened]; paper https://arxiv.org/html/2402.03216v4 [opened]
- Qwen3-Embedding-0.6B — https://huggingface.co/Qwen/Qwen3-Embedding-0.6B [opened]
- Qwen3-Reranker-0.6B — https://huggingface.co/Qwen/Qwen3-Reranker-0.6B [opened]
- KURE-v1 — https://huggingface.co/nlpai-lab/KURE-v1 [opened]
- harrier-oss-v1-0.6b — https://huggingface.co/microsoft/harrier-oss-v1-0.6b [opened]
- EmbeddingGemma-300m — https://huggingface.co/google/embeddinggemma-300m [opened]
- MMTEB 2026 standings (3rd-party blogs) — https://www.premai.io/blog/best-embedding-models-for-rag-2026-ranked-by-mteb-score-cost-and-self-hosting/ , https://supermemory.ai/blog/best-open-source-embedding-models-benchmarked-and-ranked/ [snippet]
- HF API metadata for licenses/sizes (dragonkue/BGE-m3-ko, multilingual-e5-large-instruct, jina v5/v3/m0, mxbai-rerank-base-v2, ColSmol-256M, etc.) — https://huggingface.co/api/models/<id> [opened]

PostgreSQL·하이브리드
- pgvector README & `src/sparsevec.h` — https://github.com/pgvector/pgvector [opened]
- PostgreSQL 18 text search ranking — https://www.postgresql.org/docs/current/textsearch-controls.html [opened]
- PGroonga vs pg_bigm — https://pgroonga.github.io/reference/pgroonga-versus-pg-bigm.html [opened]
- ParadeDB Lindera (Korean) — https://www.paradedb.com/docs/documentation/tokenizers/available-tokenizers/lindera.md [opened]
- VectorChord — https://github.com/supervc-stack/VectorChord [opened]; MaxSim docs https://docs.vectorchord.ai/vectorchord/usage/indexing-with-maxsim-operators.html [opened]
- VectorChord-bm25 — https://github.com/supervc-stack/VectorChord-bm25 [opened]
- pg_textsearch — https://github.com/timescale/pg_textsearch [opened]
- textsearch_ko — https://github.com/i0seph/textsearch_ko [opened API]
- RRF (Cormack, Clarke, Büttcher, SIGIR 2009) [background]

청킹
- NVIDIA, "Finding the Best Chunking Strategy…" (2025-06-18) — https://developer.nvidia.com/blog/finding-the-best-chunking-strategy-for-accurate-ai-responses/ [opened]
- Anthropic, "Contextual Retrieval" (2024-09-19) — https://www.anthropic.com/news/contextual-retrieval [opened]
- Slide generation with neighbor slides — https://arxiv.org/pdf/2502.15412 [snippet]

데이터 출처
- USENIX OSDI '25 presenter instructions — https://www.usenix.org/node/306422 [opened]
- OSDI '25 technical sessions — https://www.usenix.org/conference/osdi25/technical-sessions [opened, measured]
- ACL Anthology attachment example — https://aclanthology.org/W18-2504/ [opened]
- ICLR 2025 VisRAG slides — https://www.iclr.cc/media/iclr-2025/Slides/27679_RMItJE2.pdf [opened]
