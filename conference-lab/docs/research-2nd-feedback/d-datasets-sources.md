# Conference Lab: 평가 데이터셋용 슬라이드·초록 소스, 재사용 데이터셋, 라벨링 프로토콜, 법적 메모

- 작성일: 2026-11-02
- 범위: (1) 슬라이드+초록 수집처와 라이선스, (2) 재사용 가능한 공개 데이터셋, (3) 소규모 relevance 데이터셋 구축 방법, (4) 법적·윤리적 실무 메모
- 표기 규칙
  - **[opened]**: 페이지·파일·API 응답을 직접 열거나 내려받아 확인함
  - **[snippet]**: 검색 결과 요약에서만 확인함. 원문은 열지 않음
  - **[computed]**: 공개 원자료(XML, HTML)를 내려받아 직접 집계함. 방법은 본문에 적음
  - **[rec]**: 이 문서 작성자의 권고. 사실 주장이 아님
- 법률 자문이 아니다. 4장은 실무 체크리스트다.
- 보조 데이터 파일(같은 폴더):
  - `/private/tmp/claude-501/-Users-seunghyunlee-Library-Mobile-Documents-com-apple-CloudDocs-computer-science-3-2/7d51369e-b725-438e-b228-3e6218a7621d/scratchpad/research/all_slide_links.tsv`: NeurIPS 2024–25, ICML 2024–26, MLSys 2024–26 일정 페이지의 슬라이드 PDF 링크 전체와 USENIX LLM 관련 슬라이드 링크. 5,724행.
  - `/private/tmp/claude-501/-Users-seunghyunlee-Library-Mobile-Documents-com-apple-CloudDocs-computer-science-3-2/7d51369e-b725-438e-b228-3e6218a7621d/scratchpad/research/kv_candidates.tsv`: 위 목록 중 KV/prefix/cache/serving/prefill/offload 키워드에 걸린 119건. 수동 확인 전이며 노이즈가 섞여 있다.
  - `/private/tmp/claude-501/-Users-seunghyunlee-Library-Mobile-Documents-com-apple-CloudDocs-computer-science-3-2/7d51369e-b725-438e-b228-3e6218a7621d/scratchpad/research/usenix_llm_noslides.tsv`: 슬라이드가 없는 USENIX LLM·캐시 관련 발표 73건. 초록만 있으므로 talk-level 라벨에 쓴다.
  - 슬라이드 원본은 하나도 내려받아 저장하지 않았다. HTTP 200과 content-type만 확인했다.

---

## 0. 핵심 결론 (TL;DR)

1. **ACL/EMNLP 2023–2026 본 트랙에는 Anthology 슬라이드 첨부가 사실상 없다.** [computed]
   - ACL 2023–2026, EMNLP 2023·2025, NAACL 2024·2025의 `presentation` 첨부는 0건이다.
   - 예외는 EMNLP 2024 Industry track의 19건뿐이다.
   - ACL 2023, EMNLP 2023, NAACL 2024, EACL 2024는 발표 영상(mp4)이 Anthology에 직접 올라와 있다(약 3.5k편).
   - ACL 2024 이후 슬라이드는 주로 Underline에 있다. Underline 약관은 체계적 다운로드와 DB 구축, AI 모델 "test, benchmark" 용도를 명시적으로 금지한다. 크롤링 대상으로 쓰면 안 된다. [opened]
2. **KV-cache 프로필에 가장 잘 맞는 소스는 MLSys, USENIX(OSDI/FAST/NSDI), NeurIPS/ICML 가상 사이트다.**
   - 세 곳 모두 저자가 올린 슬라이드 PDF를 로그인 없이 받을 수 있고, 같은 페이지에 초록이 있다. [opened]
   - 다만 슬라이드에 명시된 라이선스는 찾지 못했다. 저작권은 저자에게 있다고 가정해야 한다.
3. **라이선스가 깨끗한 보조 소스도 있다.** 추출 품질 라벨과 PPTX 파서 테스트용으로 쓴다.
   - ACL Anthology 첨부 슬라이드: 2016년 이후 "ACL materials"는 CC BY 4.0이다. 다만 첨부물에 같은 라이선스가 적용되는지는 명시되지 않았다.
   - SGLang 공식 학습자료 저장소: MIT 라이선스, 슬라이드 PDF 다수.
   - Zenodo의 CC BY 프레젠테이션: PPTAgent의 Zenodo10K가 파일별 license 필드를 제공한다.
4. **재사용 데이터셋**
   - 슬라이드 측: SciDuet, DOC2PPT, SlideVQA, LPM, Zenodo10K, Paper2Video, ViDoRe V3(물리 강의 슬라이드 셋, CC BY 4.0).
   - 연구자–논문 관련성 측: Stelmakh et al. gold standard(라벨 CC BY 4.0), SciRepEval(ODC-BY), SciDocs.
   - 대부분 학습보다는 평가 프로토콜 참고나 파이프라인 검증에 더 쓸모 있다.
5. **라벨링 프로토콜 참고문서**
   - TREC DL 2019의 0–3 정의와 HiCAL 기반 pooling
   - UMBRELA 프롬프트(0–3)
   - TREC 2024 RAG support 3단계 평가(Full/Partial/No)
   - AIS, FActScore, ALCE, RAGTruth
   - ViDoRe V3의 3단계 relevance와 IAA 보고 방식(Gwet's AC2 0.760, Krippendorff α 0.469)
6. **법적 실무**
   - 한국에는 아직 TDM 면책 조항이 없다. 21대 국회 개정안이 통과되지 못했다. [snippet]
   - 따라서 판단 근거는 저작권법 제35조의5(공정이용)와 제28조(인용)다. [opened]
   - 2026-02-26 문체부·저작권위원회가 생성형 AI 학습의 공정이용 안내서를 발간했다. [opened, 뉴스 기사]
   - 실무 원칙: 원본은 로컬에만 둔다. git에는 manifest(URL, sha256, 수집일, 라이선스 상태)와 라벨만 커밋한다. 재배포하지 않는다. 데모에서는 짧은 발췌와 원문 링크만 보여 준다. 가능하면 저자에게 이메일로 허락을 구한다.

---

## 1. 슬라이드 + 초록 수집처

### 1.1 ACL Anthology

**라이선스와 정책 [opened]**

- 모든 논문 페이지 footer에 다음 문구가 있다.
  - "ACL materials are Copyright © 1963–2026 ACL; other materials are copyrighted by their respective copyright holders."
  - "Materials prior to 2016 here are licensed under the Creative Commons Attribution-NonCommercial-ShareAlike 3.0 International License. Permission is granted to make copies for the purposes of teaching and research."
  - "Materials published in or after 2016 are licensed on a Creative Commons Attribution 4.0 International License."
  - 확인 페이지: https://aclanthology.org/2024.emnlp-industry.22/
- FAQ(https://aclanthology.org/faq/)의 첨부(attachment) 관련 내용:
  - 첨부는 camera-ready 제출 시 함께 들어오는 보조 파일이다.
  - 출판 후 첨부를 받는 공식 절차는 없다("We do not have a formal process for accepting attachments submitted after initial publication").
  - 예외(포스터, 인기 발표 등)는 GitHub issue로 사례별 처리한다.
  - **첨부 슬라이드에 대한 별도 라이선스 문구는 없다.**
  - 이 정책은 "ACL materials"에만 적용되고 제3자 자료는 제외된다.
- **해석 [rec]:** 저자가 올린 슬라이드가 "ACL materials"(CC BY 4.0)인지, "other materials"(저자 저작권)인지는 문서상 모호하다. 슬라이드 안의 제3자 이미지는 어느 쪽이든 별도 저작권이다. 따라서 CC BY라고 단정하지 말고 "Anthology가 CC BY 4.0을 표방하나 첨부물 적용은 불명확"이라고 기록한다.

**슬라이드가 실제로 있는 곳 [computed]**

방법: acl-org/acl-anthology의 `data/xml`(커밋 f54ed9d, 2026-10-30)을 sparse clone했다. 이후 `<attachment type="presentation|slides">`를 집계했다.

- 스키마: `attachment`는 `type` 속성(NCName)과 파일명을 가진다. 영상은 별도 `<video href=…>` 요소다. 출처: `data/xml/schema.rnc` [opened]
- 전체 첨부 유형 상위: checklist 3,214 / software 1,628 / supplementarymaterial 723 / **presentation 711** / poster 345 …
- 컬렉션별 presentation 첨부:
  - 구 ID 체계: **ACL 2018(P18) 145**, NAACL 2019(N19) 42, W15 34, ACL 2017(P17) 23, ACL 2019(P19) 10
  - 신 ID 체계: AMTA 2020 39, AMTA 2022 26, MT Summit 2021 24, **EMNLP 2024 19**(전부 Industry track), ACL 2020 1
  - ACL 2021–2026, EMNLP 2023·2025, NAACL 2024·2025, EACL 2026: **0건**
  - EMNLP 2025는 대부분 `checklist` 첨부다.
- 발표 영상(mp4)이 Anthology에 직접 있는 컬렉션:
  - 2023.acl 1,091 / 2023.emnlp 1,107 / 2024.naacl 575 / 2023.findings 543 / 2024.eacl 252
  - 2024.acl 이후는 0건이다.
  - 예: https://aclanthology.org/2023.acl-long.1.mp4 → 200 video/mp4
  - **[rec]** 영상에서 키프레임을 추출하고 OCR하면 슬라이드를 복원할 수 있다(LPM 파이프라인과 같은 방식). 라이선스 해석은 슬라이드 첨부와 마찬가지로 모호하다.
- 첨부 URL 패턴은 `https://aclanthology.org/attachments/<파일명>`이다.
  - 예: https://aclanthology.org/attachments/2024.emnlp-industry.22.presentation.pdf → 200 application/pdf [opened]
  - 예: https://aclanthology.org/attachments/P18-1001.Presentation.pdf → 200 [opened]
- 초록: XML의 `<abstract>` 요소에 있다. EMNLP 2024 Industry 슬라이드 보유 19편은 모두 초록이 있다. [computed]
- KV-cache 프로필과 관련된 ACL 쪽 후보 [computed]:
  - 2024.emnlp-industry.22 *ScaleLLM: A Resource-Frugal LLM Serving Framework*: 슬라이드 있음
  - 2024.emnlp-industry.33 *FastAdaSP*: 슬라이드 있음
  - 2024.emnlp-industry.34 *TensorOpera Router*: 슬라이드 있음
  - 2024.naacl-long.88 *REST: Retrieval-Based Speculative Decoding*: 영상 있음
  - 2023.emnlp-main.794 *Context Compression for Auto-regressive Transformers with Sentinel Tokens*: 영상 있음
  - 2023.emnlp-main.98 *The Framework Tax*: 영상 있음

**프로그램 접근 [opened, 소스 코드 확인. 실행은 하지 않음]**

- 패키지: `pip install acl-anthology`(Python ≥3.11)
- `Anthology.from_repo()`가 GitHub 데이터를 내려받는다.
- `Paper.attachments`는 `(type, AttachmentReference)` 튜플이다. `AttachmentReference.url`이 실제 URL을 만든다. `Paper.abstract`, `Paper.videos`도 있다.
- 사용 예:

```python
from acl_anthology import Anthology
anth = Anthology.from_repo()
for p in anth.papers("2024.emnlp"):          # collection id로 필터
    for typ, att in p.attachments:
        if typ.lower() in ("presentation", "slides"):
            print(p.full_id, att.url, str(p.title), p.abstract is not None)
```

- 대안: 패키지 없이 XML을 직접 파싱해도 된다. 이 조사에서 쓴 스크립트는 `scratchpad/research/scripts/aa_slides.py`다.

**Underline: ACL 2024 이후 슬라이드의 실제 위치 [opened]**

- ACL 2024 강연 페이지(예: https://underline.io/lecture/103363)의 Downloads에 "Slides"가 있다.
- Underline Terms of Use(https://underline.io/terms-of-use, Effective Date May 1, 2026, Last Updated April 28, 2026)의 "9. Prohibited Uses":
  - "copy, download, scrape, crawl, harvest, rip, capture, reproduce, or store videos, streams, transcripts, metadata, slides, posters, abstracts, papers, or other Content except as expressly permitted"
  - "systematically download, extract, mirror, index, or build a database from the Services or Content"
  - "use the Services or Content to train, fine-tune, **test, benchmark**, or build artificial intelligence models, machine learning systems, search engines … without Underline's prior written consent"
- 같은 약관의 다른 문구:
  - "Underline does not claim ownership of speaker presentations, slides, posters …" → 저작권은 저자에게 있다.
  - 허용 용도에는 "non-commercial educational, scholarly, research … purposes"가 포함된다.
- **결론 [rec]:** Underline은 자동 수집과 평가셋 구축에 쓰지 않는다. 특정 ACL 발표가 꼭 필요하면 저자에게 직접 PDF를 요청한다.

### 1.2 USENIX (OSDI / ATC / FAST / NSDI)

**공개 정책 [opened]**

- 모든 발표 페이지에 다음 문구가 있다.
  - "USENIX is committed to Open Access to the research presented at our events. Papers and proceedings are freely available to everyone once the event begins. Any video, audio, and/or slides that are posted after the event are also free and open to everyone."
  - 예: https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin
- 이 문구는 **무료 공개(접근)를 약속할 뿐 CC 같은 재사용 라이선스가 아니다.**
- 과거 USENIX 저자 동의서는 "Copyright to this work is retained by the author[s]"와 USENIX에 대한 비독점 출판권을 규정했다. 최신 양식은 확인하지 못했다. [snippet] (https://static.usenix.org/events/consent_sample.html 외)
- robots.txt에 `Crawl-delay: 10`이 있다. 수집할 때 10초 간격을 지킨다. [opened]

**슬라이드 URL 패턴 [opened]**

- `https://www.usenix.org/system/files/<conf>_slides-<author>.pdf`. 발표 페이지 HTML에 링크가 있다.
- 초록은 같은 페이지 본문에 있다. BibTeX에 저자 목록이 있다.

**보유율 [computed]**

- 방법: 2024–2026 technical-sessions 페이지에서 LLM/KV/cache/serving/inference 키워드가 든 제목 127건을 골라 각 페이지의 slides 링크 유무를 확인했다.
- 결과(슬라이드 있음/전체):
  - OSDI'24 5/13, ATC'24 4/11, **ATC'25 0/22**
  - FAST'25 4/5, FAST'26 5/7
  - NSDI'25 6/8, NSDI'26 14/29
  - **OSDI'25 1/6**, OSDI'26 15/26
- 연도와 학회에 따라 편차가 크다. ATC'25는 슬라이드가 한 건도 없었다.

### 1.3 MLSys, NeurIPS, ICML, ICLR (같은 가상 사이트 플랫폼)

**MLSys [opened/computed]**

- 일정 페이지(`/Conferences/<year>/Schedule`)에 저자 업로드 PDF 링크가 있다. 형식: `https://mlsys.org/media/mlsys-<year>/Slides/<id>.pdf`
- 고유 슬라이드 링크 수: 2024년 17, 2025년 23, **2026년 137**
- 포스터·오럴 페이지(`/virtual/<year>/poster/<id>`)에 Abstract가 있다.
- 일부 페이지는 SlidesLive 임베드만 있다. 예: MLSys 2024 *Prompt Cache*(https://mlsys.org/virtual/2024/poster/2643)는 SlidesLive만 있고 PDF 링크가 없다.
- proceedings.mlsys.org에서 라이선스 문구는 찾지 못했다.

**NeurIPS / ICML [computed]**

- 같은 플랫폼이다. 슬라이드 형식: `https://neurips.cc/media/neurips-<year>/Slides/<id>.pdf`, `https://icml.cc/media/icml-<year>/Slides/<id>.pdf`
- 일정 페이지의 고유 슬라이드 링크 수:

| 학회 | 2024 | 2025 | 2026 |
|---|---|---|---|
| NeurIPS | 1,793 | 1,544 | (해당 없음) |
| ICML | 469 | 618 | 1,069 |

- 포스터 페이지에 초록이 있다(EPIC, LRAgent, KVLink에서 확인).
- NeurIPS robots.txt는 `/media`를 막지 않는다. [opened]
- 슬라이드 라이선스와 이용약관 문구는 찾지 못했다. Terms 경로 404, 검색에서도 없었다.

**ICLR [opened]**

- 2025·2026 papers/oral 목록 페이지에서 `/Slides/` PDF 링크를 찾지 못했다.
- 개별 페이지에 있을 수 있지만 확인하지 않았다.

**SGLang (NeurIPS 2024)**

- 가상 사이트 일정 페이지에 슬라이드 PDF가 없다. [computed]
- 대체 소스는 1.5절의 SGLang 학습자료 저장소다.

### 1.4 SOSP / EuroSys / SIGCOMM, Hot Chips, 산업 행사

- **SOSP 2023 vLLM/PagedAttention:** 공식 발표 슬라이드 PDF는 찾지 못했다. [snippet]
  - 대체: vLLM 1st meetup(2023-10-05) Google Slides 등 vLLM 밋업 덱(1.5절)
- **EuroSys'25 CacheBlend, SIGCOMM'24 CacheGen:** 공식 슬라이드는 찾지 못했다. 논문은 arXiv에 있다. [snippet]
- **SOSP 2025:** 서울(Lotte Hotel World, 2025-10-13~16)에서 열렸다고 인용된다. 슬라이드 공개처는 확인하지 못했다. [snippet]
- **Hot Chips:** 등록자에게 먼저 공개하고 "December: Slides and videos will be available to the public"이라고 HC2025 closing remarks에 적혀 있다. [snippet] 하드웨어 위주라 이 프로필과의 관련도는 낮다. [rec]
- **PyTorch Conference(Sched):**
  - PyTorch Conference Europe 2026의 KV-cache 라이트닝 토크 2건(event 2HipQ, 2HipK)에 첨부 슬라이드가 없었다. [opened]
  - 2025 SF 행사의 Sched 이벤트명은 찾지 못했다.
- **KubeCon EU 2025·2026(Sched):** KV/inference 키워드 27개 세션 페이지를 확인했다. 첨부 PDF가 하나도 없었다. [computed]
- **Ray Summit:** 확인하지 못했다(조사 시간 부족).

### 1.5 오픈소스 프로젝트 밋업 덱 (KV-cache 프로필에 유용)

**vLLM 밋업 [opened]**

- 현재 문서(docs/community/meetups.md)는 vllm.ai/events로 이동했고, 이벤트 페이지는 JS 로딩이라 내용을 보지 못했다.
- 커밋 da8e1a1bf9(2025-11-27) 판의 목록에는 2023-10 first meetup부터 2025-11 Bangkok까지 Google Slides·Drive 링크가 정리되어 있다.
- 그중 **vLLM Korea Meetup(2025-08-19, 서울, Red Hat·Rebellions 주최, SqueezeBits·PyTorch KR 참여)**:
  - 슬라이드: https://drive.google.com/file/d/1bcrrAE1rxUgx0mjIeOWT6hNe2RefC5Hm/view
  - Drive 파일명: "vLLM Korea Meetup (2025-08-19).pdf"
  - 행사 페이지: https://luma.com/cgcgprmh
  - 라이선스 표기는 없다.

**SGLang 학습자료 [opened]**

- 저장소: https://github.com/sgl-project/sgl-learning-materials. GitHub API 기준 저장소 라이선스는 **MIT**다.
- `slides/` 폴더에 PDF 약 25개가 있다. 예: `lmsys_1st_meetup_sglang.pdf`, `sglang_v0_2.pdf`, `lmsys_1st_meetup_deepseek_mla.pdf`, `Possible_Timing_Side_Channel_Of_KV_Cache.pdf`, `sglang_pytorch_2025.pdf`.
- 라이선스가 명시된 몇 안 되는 LLM 서빙 덱 소스다.
- 다만 저장소 라이선스가 슬라이드 안의 제3자 그림까지 덮는지는 별개 문제다. [rec]

### 1.6 한국 소스

**학술대회 (KCC/KSC/HCLT/한국HCI) [snippet]**

- 발표 슬라이드 공개 저장소는 찾지 못했다.
- 논문은 학회 디지털 라이브러리나 DBpia에 있다고 알려져 있다. 슬라이드는 연구실·개인 홈페이지에 산발적으로 있을 뿐이다.
- ACL Anthology에는 HCLT 같은 한국 학술대회 컬렉션이 없다(PACLIC은 있음). [computed]
- 2024–2026 "Korean" 제목 논문 134편 중 슬라이드 첨부는 0건이다. [computed]
- **[rec]** 한국어 학술 덱이 필요하면 저자(지도교수 네트워크 포함)에게 직접 받는 것이 현실적이다.

**기업 기술 컨퍼런스: Kakao if(kakao) 2024, Speaker Deck [opened]**

https://speakerdeck.com/kakao 에 다음 덱이 있다. 모두 2024-11-01 게시, inLanguage "ko", "Download PDF" 버튼이 있다.

- `ifkakao24-5` *지연 시간 순삭! LLM 추론 구조와 효율적 애플리케이션 설계*
  - 설명: "LLM의 시퀀스 생성 메커니즘을 분석하여 효율적인 활용 방안…"
  - 페이지 HTML에 prefix 언급이 2회 있다.
  - **에이전트·애플리케이션 설계 관점이라 프로필과 잘 맞는다.**
- `ifkakao24-31` *빠르고 비용 효율적으로 LLM 서빙하기*
- `ifkakao24-20` *LLM 서빙하기*(카카오페이)
- Speaker Deck ToS(https://speakerdeck.com/tos):
  - "scrape, reproduce, redistribute, frame, mirror, create derivative works from …"를 "Except as authorized by law or as permitted by us in writing" 조건으로 금지한다.
  - 사이트 footer: "All slide content and descriptions are owned by their creators."
  - **[rec]** 수동 다운로드 소수만 쓰고, 덱별로 카카오 기술블로그나 발표자에게 허락을 구한다.

**NAVER DEVIEW / DAN [snippet]**

- DEVIEW 2021 "HyperCLOVA 서빙" 세션이 있었다는 보도자료는 확인했다.
- 2023 이후 LLM 추론 세션의 슬라이드 공개처는 찾지 못했다.

**한국 저자의 국제학회 덱 (한국어 허락 요청이 쉬움) [opened]**

- OSDI'24 *InfiniGen*: Wonbeom Lee, Jungi Lee, Junghwan Seo, Jaewoong Sim. 페이지에 Seoul National University가 있다. 슬라이드 있음.
- OSDI'26 *Revisiting Pipeline Parallelism for LLM Serving*: Soonjae Hwang, Jeongseob Ahn. 페이지에 Korea University가 있다. 슬라이드 있음.
- OSDI'26 *Strata*: 페이지에 UNIST가 언급된다. 슬라이드 없음.

### 1.7 라이선스가 명확한 대체 소스: Zenodo [opened]

- Zenodo REST API(`https://zenodo.org/api/records?type=presentation&q=…`)는 레코드별 `license`(대부분 cc-by-4.0)와 파일 목록(PDF/PPTX)을 준다.
- `q=llm inference` 결과 프레젠테이션은 731건이지만 ML 시스템과의 관련도가 낮고 품질 편차가 크다. `q="kv cache"`는 0건이다.
- **[rec]** relevance 셋보다는 **PPTX 파싱과 추출 품질 라벨의 라이선스 깨끗한 연습셋**으로 쓴다. Zenodo10K(2.1절)가 이미 10,448개 PPTX의 URL과 license 메타데이터를 정리해 두었다.

### 1.8 KV-cache 프로필용 후보 덱

프로필: kv cache reuse / inference optimization. 현재 문제: skill schema optimized for kv cache reuse in an agent system.

아래 23건은 **모두 HTTP 200 PDF 응답을 확인했다.** [opened] 초록은 각 발표 페이지에 있다. 관련도 추정(★)은 작성자 판단이다. [rec]

| # | 발표 (학회) | 슬라이드 URL | 관련도 추정 |
|---|---|---|---|
| 1 | CacheSlide: Cross Position-Aware KV Cache Reuse (FAST'26). 초록: "agent-based applications with complex prompt structures comprising both invariant and dynamic segments" | https://www.usenix.org/system/files/fast26_slides_liu-yang.pdf | ★★★ 문제와 거의 같음 |
| 2 | EPIC: Efficient Position-Independent Caching (ICML'25) | https://icml.cc/media/icml-2025/Slides/43926.pdf | ★★★ |
| 3 | KVLink: Efficient KV Cache Reuse (NeurIPS'25) | https://neurips.cc/media/neurips-2025/Slides/116061_qIBpEIC.pdf | ★★★ |
| 4 | LRAgent: KV Cache Sharing for Multi-LoRA LLM Agents (ICML'26) | https://icml.cc/media/icml-2026/Slides/61572.pdf | ★★★ |
| 5 | ContextPilot: Fast Long-Context Inference via Context Reuse (MLSys'26) | https://mlsys.org/media/mlsys-2026/Slides/3587.pdf | ★★★ |
| 6 | Using Span Queries to Optimize Cache and Attention Locality (MLSys'26) | https://mlsys.org/media/mlsys-2026/Slides/3747_FfJdljm.pdf | ★★★ |
| 7 | Generative Caching for Structurally Similar Prompts and Responses (NeurIPS'25) | https://neurips.cc/media/neurips-2025/Slides/118483_yFf2A4d.pdf | ★★ (structure·schema 관점) |
| 8 | Transcending Cost-Quality Tradeoff in Agent Serving via Session-Awareness (NeurIPS'25) | https://neurips.cc/media/neurips-2025/Slides/117996_cOx7IYM.pdf | ★★ |
| 9 | FlashAgents: Multi-Agent LLM Systems via Streaming Prefill Overlap (MLSys'26) | https://mlsys.org/media/mlsys-2026/Slides/3537_WMw6BYe.pdf | ★★ |
| 10 | BatchLLM: Global Prefix Sharing (MLSys'26) | https://mlsys.org/media/mlsys-2026/Slides/3833.pdf | ★★ |
| 11 | Marconi: Prefix Caching for the Era of Hybrid LLMs (MLSys'25) | https://mlsys.org/media/mlsys-2025/Slides/3260.pdf | ★★ |
| 12 | Mooncake: KVCache-centric Architecture (FAST'25) | https://www.usenix.org/system/files/fast25_slides-qin.pdf | ★★ |
| 13 | IMPRESS: Multi-Tier Prefix KV Storage (FAST'25) | https://www.usenix.org/system/files/fast25_slides-chen-weijian-impress.pdf | ★★ |
| 14 | Not All Prefills Are Equal: PPD Disaggregation for Multi-turn Serving (ICML'26) | https://icml.cc/media/icml-2026/Slides/64036.pdf | ★★ |
| 15 | Hippocampus: Memory Module for Agentic AI (MLSys'26) | https://mlsys.org/media/mlsys-2026/Slides/3863.pdf | ★★ |
| 16 | DéjàVu: KV-cache Streaming (ICML'24) | https://icml.cc/media/icml-2024/Slides/34760.pdf | ★ |
| 17 | InfiniGen: Dynamic KV Cache Management (OSDI'24, SNU) | https://www.usenix.org/system/files/osdi24_slides-lee.pdf | ★ |
| 18 | DistServe: Disaggregating Prefill and Decoding (OSDI'24) | https://www.usenix.org/system/files/osdi24_slides-zhong-yinmin.pdf | ★ |
| 19 | Sarathi-Serve (OSDI'24) | https://www.usenix.org/system/files/osdi24_slides-agrawal.pdf | ★ |
| 20 | ECHO: KV Cache Offloading with Lossless Prefetching (OSDI'26) | https://www.usenix.org/system/files/osdi26_slides-liu_guangda.pdf | ★ |
| 21 | No Buffer, No Bottleneck: Zero-Copy KV Cache Offloading (OSDI'26) | https://www.usenix.org/system/files/osdi26_slides-luo.pdf | ★ |
| 22 | OPKV: Recallable Sparsity in Paged KV Cache (MLSys'26) | https://mlsys.org/media/mlsys-2026/Slides/3844_RqcbN0P.pdf | ★ |
| 23 | Keyformer: KV Cache Reduction (MLSys'24) | https://mlsys.org/media/mlsys-2024/Slides/2646_kDMaJJA.pdf | ★ |

**초록만 있는 관련 발표(슬라이드 없음)** [computed/opened]

talk-level 라벨만 붙이는 용도다.

- ATC'24 *CachedAttention*(multi-turn KV reuse)
- ATC'25 *KVCache Cache in the Wild*
- NSDI'26 *DroidSpeak*(KV sharing across fine-tuned variants)
- NSDI'26 *Agentix*
- OSDI'26 *Strata*
- OSDI'24 *Parrot*
- MLSys'24 *Prompt Cache*(SlidesLive만 있음)

**Hard negative: 'cache' 키워드 함정 [opened]**

키워드 매칭만 하는 베이스라인의 약점을 드러내는 데 유용하다. [rec]

- NSDI'26 *CacheCatalyst*(웹 캐싱): https://www.usenix.org/system/files/nsdi26_slides-hosseini.pdf
- ATC'24 *StreamCache*(페이지 캐시): https://www.usenix.org/system/files/atc24_slides-li-zhiyue.pdf
- FAST'25 *3L-Cache*
- OSDI'26 *WriteGuards*

**한국어 덱** [opened]

- if(kakao)24-5, 24-31, 24-20(Speaker Deck)
- vLLM Korea Meetup 2025 덱(Google Drive)
- 영어 덱이지만 한국 저자: InfiniGen(SNU), Revisiting PP(Korea Univ.)

---

## 2. 재사용·참고용 공개 데이터셋

| 데이터셋 | 내용·규모 | 라이선스 | 슬라이드 다운로드 | Conference Lab 활용 |
|---|---|---|---|---|
| **SciDuet** (Sun et al., NAACL 2021, `2021.naacl-main.111`) | 논문–슬라이드 쌍. 1,088편 / 10,034장. Train/Dev/Test 952/55/81. 출처는 ICML'19, NeurIPS'18·'19, ACL Anthology [opened, 논문 본문] | 코드 Apache-2.0 [opened]. "Due to copyright issues, we can only release a portion" → **SciDuet-ACL만 공개**. ICML/NeurIPS 부분은 스크립트로 재구성 [opened] | ACL 부분은 가공 데이터로 제공. 원본은 스크립트로 수집 | 슬라이드 텍스트 추출 베이스라인(pdftotext, 원래는 Watson Discovery + Tesseract) [opened]. 저작권 처리 방식(부분 공개 + 재구성 스크립트)이 그대로 본받을 모델 |
| **DOC2PPT** (Fu et al., AAAI 2022) | 약 6K 쌍. 4,686/592/595 = 5,873. CV/NLP/ML 학회 [snippet]. 테스트셋은 AMT 수작업 정합 [opened, 프로젝트 페이지] | 프로젝트 페이지에 라이선스 표기 없음 [opened] | Google Drive 폴더 링크 있음(https://doc2ppt.github.io/) [opened] | 문서–슬라이드 정합 라벨 설계 참고 |
| **SlideVQA** (Tanaka et al., AAAI 2023) | SlideShare 덱 2,619개 × 20장. QA 14,484개, bbox 890,945개. evidence page 라벨 [opened README] | NTT "Software License Agreement for Evaluation": 내부 평가 용도만, 재배포·제3자 공개 금지 [opened] | HF `NTT-hil-insight/SlideVQA`(gated: auto) [opened] | 슬라이드 단위 evidence selection 평가 설계 참고. 재배포 불가에 유의 |
| **LPM** (Lee et al., ICCV 2023) | 9,000장 이상의 강의 슬라이드, 180시간 이상 영상과 음성 정렬 [opened README] | **CC BY-NC-SA 4.0** [opened] | 슬라이드 이미지는 직접 공유하지 않음. 전처리 스크립트로 영상에서 복원 [opened] | 영상→슬라이드 복원 파이프라인 참고(ACL 2023 영상에 적용 가능) |
| **Zenodo10K** (PPTAgent, EMNLP 2025, `2025.emnlp-main.728`) | Zenodo에서 수집한 PPTX 10,448개의 메타데이터(filename, url, **license**, title, doi, checksum) [opened HF card] | HF 카드에 license 필드 없음. 파일별 license 컬럼 있음. 코드 MIT [opened] | URL로 개별 다운로드 | **라이선스가 깨끗한 PPTX 추출 품질 라벨링 셋** [rec] |
| **Paper2Video** (2025, arXiv 2510.05096) | 논문 101편 + 저자 녹화 발표 영상 + 원본 슬라이드 + 화자 메타데이터 [snippet] | GitHub·HF 태그 MIT [opened]. 원 슬라이드·영상 권리와는 별개 [rec] | HF `ZaynZhu/Paper2Video` [opened] | 논문–슬라이드–발표 3자 정렬 셋. ML/CV/NLP 위주 |
| **TSBench** (Talk to Your Slides, arXiv 2505.11604) | 슬라이드 **편집** 지시 379개(시드 56개) [snippet] | 미확인 | 미확인 | 이 프로젝트와는 관련이 적다(검색·생성이 아니라 편집) |
| **ViDoRe V3** (ACL 2026, `2026.acl-long.755`) | 10개 셋, 약 26,000쪽, 3,099 질의 × 6개 언어. **Physics 셋의 주 모달리티가 "Slides"**(프랑스어 강의) [opened] | HF 공개 셋 **CC BY 4.0** [opened API] | HF `vidore/vidore_v3_physics` 등 | relevance 라벨 프로토콜과 IAA 보고의 직접 참고(3장). 슬라이드 검색 베이스라인 평가 |
| **M3AV** (ACL 2024, `2024.acl-long.489`) | 약 367시간 학술 강연 영상. 슬라이드 텍스트와 음성 사람 주석 [snippet] | 미확인 | 미확인 | 강연–슬라이드 정렬 참고 |
| **Stelmakh et al. 2023** "Gold Standard Dataset for the Reviewer Assignment Problem" | 연구자 58명이 자신이 읽은 논문에 대한 리뷰 전문성을 자기 평가. 477개 점수, 1–5 척도 [opened] | 코드 MIT. **`evaluations.csv`는 CC BY 4.0**. S2 메타데이터·논문 텍스트는 제3자 권리 [opened] | 해당 없음 | **"연구자 프로필 ↔ 문서" 관련성을 연구자 본인이 판단하는 설계의 선례.** 알고리즘 오류율 12–30%(쉬움), 36–43%(어려움). 제목+초록 기준 SPECTER2 최고. 기성 LLM은 전문 방법보다 낮음 [opened] |
| **SciRepEval** (EMNLP 2023, `2023.emnlp-main.338`) | 과학문서 표현 벤치마크. 24 tasks(신규 8). classification/regression/ranking/search [opened] | 집합 벤치마크 **ODC-BY**. 구성 셋별 라이선스는 별도. 코드 Apache-2.0 [opened] | 해당 없음 | 프로필–초록 임베딩 모델 선택(SPECTER2 등)의 근거 |
| **SciDocs** (SPECTER, ACL 2020) | 인용·조회·추천 기반 과제 | MTEB 사본 `mteb/scidocs` cc-by-sa-4.0 태그 [opened]. 원 저장소는 SciRepEval 사용 권고 [opened] | 해당 없음 | 레거시 비교용 |

**정리 [rec]**

- 슬라이드 원본까지 재배포 가능한 셋은 Zenodo10K(파일별 CC)와 ViDoRe V3(CC BY 4.0) 정도다. 나머지는 재구성 스크립트로 제공하거나 비상업 평가 전용이다.
- 이 프로젝트의 평가셋은 도메인(ML 시스템)과 프로필 조건이 특수하다. 기존 셋은 프로토콜 참고, 추출기·검색기 sanity check, 임베딩 모델 선택에 쓰고, 본 평가는 1.8절 덱으로 자체 구축하는 것이 맞다.

---

## 3. 소규모 relevance 데이터셋 잘 만들기

### 3.1 참고 프로토콜 (원문 확인분)

**TREC Deep Learning 2019 Overview** (arXiv 2003.07820) [opened, PDF 텍스트 추출]

- 문서 과제 4단계 정의:
  - "[3] Perfectly relevant: Document is dedicated to the query, it is worthy of being a top result…"
  - "[2] Highly relevant: …provides substantial information on the query."
  - "[1] Relevant: …provides some information relevant to the query, which may be minimal."
  - "[0] Irrelevant: …does not provide any useful information about the query."
- 패시지 과제 정의:
  - [3] dedicated + exact answer
  - [2] some answer, unclear or hidden among extraneous information
  - [1] Related, does not answer
  - [0] nothing to do
- Pooling 절차:
  - 모든 run의 top-10을 pool로 묶는다.
  - 이후 HiCAL(active learning)로 100건을 추가 판정한다.
  - 판정 수 2R+100을 목표로 반복한다.
  - 관련 문서가 너무 많은 주제는 버린다.
  - 최종 평가셋은 관련 문서 3건 이상, R*/J < 0.6인 주제 43개다.
- 이진 지표는 문서 과제에서 ≥1, 패시지 과제에서 ≥2를 관련으로 본다. nDCG는 등급을 그대로 쓴다.

**UMBRELA** (arXiv 2406.06519, 코드 Apache-2.0) [opened]

- `qrel_zeroshot_bing.yaml` 프롬프트가 위 0–3 패시지 정의를 거의 그대로 쓴다.
- 판단 단계: intent 고려 → match(M) → trustworthiness(T) → final score(O).
- TREC 2024 RAG Track 관련성 평가 보조에 쓰였다. [snippet]
- **LLM 사전 라벨러로 쓰고 사람이 검수하는 방식의 표준 템플릿이다.**

**TREC 2024 RAG support 평가** (Thakur et al., SIGIR 2025, arXiv 2504.15205) [opened abstract]

- 36개 주제, 45개 제출물을 3단계 support 척도로 판정했다.
- GPT-4o와 사람의 완전 일치는 처음부터 수작업 시 56%, LLM 예측을 사후 편집하면 72%였다.
- 2025 overview 기준 가중치는 Full 1.0, Partial 0.5, No 0이다. 인용이 없는 문장은 자동으로 No support다. [snippet]

**AIS** (Rashkin et al., CL 2023, `2023.cl-4.2`) [snippet]

- "Attributable to Identified Sources" 2단계 주석 파이프라인을 제안한다.
- 전체 가이드라인은 부록에, 데이터는 google-research-datasets/AIS에 있다.

**생성 사실 grounding 관련 [opened, Anthology XML 초록]**

- FActScore(`2023.emnlp-main.741`): 생성문을 atomic fact로 쪼개 지지율을 계산한다.
- ALCE(`2023.emnlp-main.398`): citation quality 자동 지표(인용 재현율·정밀도).
- RAGTruth(`2024.acl-long.585`): 약 18,000개 RAG 응답에 대한 응답 단위와 단어 단위 환각 주석.

**ViDoRe V3** [opened]

- relevance 3단계: Not Relevant / Critically Relevant / Fully Relevant.
- 질의당 주석자 1–3명과 리뷰어. VLM으로 high-recall 사전 필터링.
- IAA: **Gwet's AC2 0.760, Krippendorff's α(ordinal) 0.469.** 사전 필터링 때문에 분포가 치우쳐 α가 낮게 나왔다고 저자들이 설명한다.
- **작은 셋에서 kappa나 α가 낮게 나올 때 함께 보고할 지표의 근거가 된다.**

**Artstein & Poesio 2008** "Inter-Coder Agreement for Computational Linguistics"(`J08-4004`)

- IAA 지표 선택(κ, α, 가중치)의 표준 레퍼런스다. 제목과 ID만 확인했다. [opened]

### 3.2 Conference Lab 적용안 [rec]

**(a) Profile ↔ talk relevance (0–3, TREC DL 문서 정의를 프로필에 맞게 변형)**

- 3 = 발표가 프로필의 *현재 문제*(에이전트 skill schema의 KV-cache 재사용)를 직접 다루거나, 바로 적용 가능한 방법을 제시한다. 예: CacheSlide, EPIC.
- 2 = 핵심 키워드 영역(KV-cache 재사용, prefix caching)에서 실질적인 기법이나 결과를 제공하고, 옮겨 쓸 수 있다. 예: Marconi, Mooncake.
- 1 = 같은 큰 분야(LLM inference/serving)지만 현재 문제에는 간접적이다. 예: Sarathi-Serve, 양자화.
- 0 = 무관하다. 'cache'라는 단어만 같은 경우도 포함한다. 예: CacheCatalyst.

**(b) Profile ↔ slide relevance (0–3, TREC DL 패시지 정의를 변형)**

- 3 = 이 슬라이드만으로 문제에 쓸 수 있는 구체적 기법, 수치, 설계를 얻는다.
- 2 = 유용한 내용이 있지만 다른 슬라이드 맥락이 필요하거나 일부만 해당한다.
- 1 = 주제는 관련 있지만 정보가 없다. 예: 제목·목차·motivation 일반론.
- 0 = 무관하다. 예: 감사 슬라이드, 팀 소개.

**(c) Generated fact grounding**

- 라벨: Full / Partial / No support(TREC RAG 2024)와 Contradicted 플래그.
- 추가 판정: 인용한 슬라이드 번호가 맞는지(citation precision). 맞는 슬라이드가 따로 있었는지(citation recall, ALCE 방식).
- 여러 주장이 섞인 문장은 FActScore처럼 atomic fact로 나눠 판정한다.
- application idea는 사실이 아니므로 "근거 슬라이드와 논리적으로 연결되는가(0–2)"를 별도 축으로 둔다.

**(d) Slide extraction quality**

- 슬라이드당 판정 항목:
  - 텍스트 완전성 0–2
  - 읽기 순서 0–2
  - 수식·표·그림 캡션 보존 0–2
  - 노이즈(헤더·푸터·페이지 번호) 유무
- 추출기 비교 대상: pdftotext(SciDuet 방식), PyMuPDF, OCR.
- 라이선스가 깨끗한 Zenodo CC BY PPTX와 ACL 첨부 PDF를 먼저 쓴다.

**Pooling (TREC 축소판)**

1. 시스템 3–4개를 둔다: BM25(슬라이드 텍스트·초록), 밀집 임베딩(SPECTER2 또는 다국어 임베딩), LLM reranker, 본 시스템.
2. 각 시스템의 top-k(talk는 10, slide는 talk당 5)를 합쳐 pool을 만든다.
3. pool 밖에서 무작위 샘플(예: 10–20%)을 추가 판정해 놓친 관련 문서 비율을 추정한다.
4. UMBRELA식 LLM 사전 라벨은 *보조*로만 쓰고, 최종 라벨은 사람이 정한다. RAG 2024에서 사후 편집 시 일치율이 56%에서 72%로 올랐다. 사전 라벨이 앵커링 편향을 만들 수 있으므로 사용 여부를 보고서에 명시한다.

**IAA (2인 팀)**

- 두 사람이 독립 판정한다. 가능하면 전량, 최소 30%다.
- 보고할 지표:
  - quadratic-weighted Cohen's κ(서열 척도)
  - Krippendorff's α(ordinal)
  - 이진 축약(≥2) κ
  - 혼동행렬
- 분포가 치우치면 ViDoRe V3처럼 Gwet's AC2를 함께 보고한다.
- 불일치는 토론으로 조정(adjudication)하고, 조정 전후 수치를 모두 남긴다.
- 프로필 주인(팀원)의 판정을 별도 "self-assessed" 라벨로 둔다. Stelmakh et al.의 자기평가 gold standard와 같은 설계로, 제3자 판정과 비교할 수 있다.

---

## 4. 법적·윤리적 실무 메모 (법률 자문 아님)

### 4.1 한국 저작권법

**제35조의5(저작물의 공정한 이용) [opened, korea.legal 조문 사본]**

- ① "…저작물의 일반적인 이용 방법과 충돌하지 아니하고 저작자의 정당한 이익을 부당하게 해치지 아니하는 경우에는 저작물을 이용할 수 있다."
- ② 고려사항:
  1. 이용의 목적 및 성격
  2. 저작물의 종류 및 용도
  3. 이용된 부분이 저작물 전체에서 차지하는 비중과 그 중요성
  4. 저작물의 이용이 그 저작물의 현재 시장 또는 가치나 잠재적인 시장 또는 가치에 미치는 영향
- 개정 이력: 제1항 2016.3.22, 2019.11.26, 2023.8.8.

**제28조(공표된 저작물의 인용) [opened]**

- "공표된 저작물은 보도ㆍ비평ㆍ교육ㆍ연구 등을 위하여는 정당한 범위 안에서 공정한 관행에 합치되게 이를 인용할 수 있다."
- **[rec]** 데모 UI에서 슬라이드 발췌를 보여 줄 때 주된 근거가 된다. 짧은 발췌, 출처 표시, 원문 링크를 갖춘다.

**TDM(정보분석) 면책**

- 21대 국회에 저작권법 개정안으로 발의됐지만(2021년 도종환 의원안 제43조) 통과되지 못했다. [snippet] 출처: 전자신문 2025-01-17 칼럼, cblaw.net
- 2026년 통과된 저작권법 개정(1월 29일 불법유통 대응, 3월 31일 신탁관리단체)은 TDM과 무관한 것으로 보도됐다. [snippet]
- **결론:** 현재 AI·데이터 분석 목적 이용은 제35조의5 공정이용으로 판단한다.

**정부 안내서**

- 문체부·한국저작권위원회는 2026-02-26 『생성형 인공지능(AI)의 저작물 학습에 대한 '저작권법'상 공정이용 안내서』를 발간했다. [opened, 뉴시스]
- 내용: 4개 판단 요소를 해설하고, 공정이용이 인정될 수 있는 가상 사례와 어려운 가상 사례를 제시한다. 상업적 목적이나 웹 크롤링이라는 이유만으로 공정이용이 자동 배제되지는 않으며 종합 판단한다.
- 저작권위원회 누리집에서 받을 수 있다. 원문은 열람하지 않았다.

### 4.2 소스별 권리 상태 요약

| 소스 | 접근 | 명시 라이선스 | 자동 수집 |
|---|---|---|---|
| ACL Anthology 첨부 | 공개 | 사이트는 2016년 이후 CC BY 4.0 표방. 첨부 적용은 불명확 | GitHub XML로 메타데이터 수집 가능 |
| USENIX | "free and open to everyone" | 없음. 저자 저작권 [snippet] | robots `Crawl-delay: 10` |
| MLSys / NeurIPS / ICML | 공개 PDF | 찾지 못함 | robots가 `/media`를 막지 않음(NeurIPS) |
| Underline | 공개 다운로드 버튼 일부 | 없음. 저자 소유 | **ToS가 수집·DB 구축·AI 평가를 금지** |
| Speaker Deck | Download PDF | 없음. 제작자 소유 | ToS가 scrape·redistribute 금지 |
| SGLang materials | 공개 | MIT(저장소) | 가능 |
| Zenodo | 공개 | 레코드별(대개 CC BY 4.0) | REST API |

### 4.3 실무 권고 [rec]

1. **원본 덱은 git에 넣지 않는다.**
   - `.gitignore`에 `data/raw/**`, `*.pdf`, `*.pptx`, `*.key`를 넣는다.
   - 커밋하는 것: `manifest.csv`(deck_id, source_url, abstract_url, venue, year, sha256, retrieved_at, license_status ∈ {CC-BY, MIT, no-explicit-license, permission-granted}, permission_ref)와 라벨 파일. 라벨은 slide_id, 점수, 근거 문장 위치만 담는다.
2. **재배포를 하지 않는다.**
   - 팀 내부 공유는 학교 계정 드라이브 같은 비공개 저장소로 한다.
   - 중간보고서에는 덱을 첨부하지 않는다. 출처 목록과 manifest 통계만 넣는다.
3. **데모는 인용 범위로 제한한다(제28조).**
   - 슬라이드 전문이나 이미지를 통째로 다시 게시하지 않는다.
   - 1–2문장 발췌, 슬라이드 번호, 원문 링크를 표시한다.
4. **수집 예절을 지킨다.**
   - 수동 또는 저속(≥10초 간격, USENIX 기준) 다운로드를 하고 User-Agent에 연락처를 적는다.
   - Underline과 Speaker Deck은 자동 수집하지 않는다.
5. **덱으로 모델을 학습시키지 않는다.**
   - 평가와 검색 인덱스 용도만 쓴다는 사실을 문서에 남긴다. 공정이용 판단의 "이용 목적·시장 영향" 요소에 유리하다.
6. **가능하면 저자 허락을 받는다.** 특히 한국 저자 덱과 Speaker Deck 덱이 대상이다. 회신 원문을 `permissions/`에 보관한다(비공개). 영어 템플릿 예:
   > Subject: Permission to use your [VENUE YEAR] slides in a non-commercial university evaluation
   > We are undergraduate students at Konkuk University building a research prototype that retrieves relevant slides for conference attendees. We would like to use the publicly posted PDF of your talk "[TITLE]" only for internal evaluation (text extraction and relevance labeling). We will not redistribute the file, will not train models on it, will show at most short quoted excerpts with attribution and a link to the original, and will delete it on request. Would that be acceptable?
7. **개인정보와 연구윤리를 챙긴다.**
   - 슬라이드 속 인물 사진, 이메일 등은 라벨 파일에 옮기지 않는다.
   - 팀 외부 연구자를 프로필 제공자나 판정자로 모집하면 학교 IRB 면제 심의 대상인지 확인한다.

---

## 5. 확인하지 못한 것과 한계

- ICLR 개별 포스터 페이지의 슬라이드 유무, Ray Summit, PyTorch Conference 2025(SF) Sched 첨부, Hot Chips 아카이브 개별 PDF.
- SOSP/EuroSys/SIGCOMM 발표 덱의 저자 홈페이지 사본(vLLM, CacheBlend, CacheGen 등).
- NeurIPS/ICML/MLSys 가상 사이트의 이용약관 원문(경로를 찾지 못함).
- USENIX 최신 저자 동의서 원문.
- KCC/KSC/HCLT 발표자료 공개 여부(검색 결과 없음), DEVIEW/DAN 2023 이후 슬라이드.
- DOC2PPT 수치는 검색 요약 기준이다. TSBench, M3AV, Paper2Video 상세 수치도 [snippet]이다.
- 문체부 안내서 원문 미열람, 저작권법 제30조(사적이용) 미확인.
- acl-anthology 패키지 예시 코드는 소스만 읽었고 실행하지 않았다.
- `kv_candidates.tsv`는 키워드 필터 결과라 "privacy-preserving" 같은 노이즈와 누락이 있다. 1.8절 23건만 개별 확인했다.

---

## Sources

**ACL Anthology / Underline**
- https://aclanthology.org/faq/ [opened]
- https://aclanthology.org/2024.emnlp-industry.22/ [opened]
- https://aclanthology.org/attachments/2024.emnlp-industry.22.presentation.pdf [opened, HEAD]
- https://aclanthology.org/attachments/P18-1001.Presentation.pdf [opened, HEAD]
- https://aclanthology.org/2023.acl-long.1.mp4 [opened, HEAD]
- https://github.com/acl-org/acl-anthology (data/xml, schema.rnc, python/acl_anthology/{anthology,collections/paper,files}.py; 커밋 f54ed9d) [opened]
- https://acl-anthology.readthedocs.io/latest/ [opened]
- https://underline.io/lecture/103363 [opened]
- https://underline.io/terms-of-use [opened]

**USENIX**
- https://www.usenix.org/conference/osdi24/presentation/zhong-yinmin [opened]
- https://www.usenix.org/conference/{osdi24,atc24,osdi25,atc25,fast25,nsdi25,fast26,nsdi26,osdi26}/technical-sessions [opened]
- https://www.usenix.org/robots.txt [opened]
- https://static.usenix.org/events/consent_sample.html [snippet]
- 슬라이드 PDF는 1.8절 표 참고 [opened, HEAD]

**MLSys / NeurIPS / ICML / ICLR**
- https://mlsys.org/Conferences/2024/Schedule, /2025/Schedule, /2026/Schedule [opened]
- https://mlsys.org/virtual/2024/poster/2643 [opened]
- https://mlsys.org/virtual/2026/poster/3587, /3747; https://mlsys.org/virtual/2025/poster/3260 [opened]
- https://neurips.cc/Conferences/2024/Schedule, /2025/Schedule [opened]
- https://icml.cc/Conferences/2024/Schedule, /2025/Schedule, /2026/Schedule [opened]
- https://icml.cc/virtual/2025/poster/43926 [opened]
- https://icml.cc/virtual/2026/poster/61572 [opened]
- https://neurips.cc/virtual/2025/poster/116061 [opened]
- https://neurips.cc/robots.txt [opened]
- https://iclr.cc/virtual/2025/papers.html [opened]
- https://proceedings.mlsys.org/ [opened]

**산업·오픈소스**
- https://github.com/vllm-project/vllm/blob/da8e1a1bf9/docs/community/meetups.md [opened]
- https://luma.com/cgcgprmh [opened]
- https://drive.google.com/file/d/1bcrrAE1rxUgx0mjIeOWT6hNe2RefC5Hm/view [opened, 제목만]
- https://github.com/sgl-project/sgl-learning-materials [opened]
- https://pytorchconferenceeu2026.sched.com/event/2HipQ, /event/2HipK [opened]
- https://kccnceu2025.sched.com, https://kccnceu2026.sched.com [opened]
- https://hc2025.hotchips.org/assets/program/conference/day2/hc2025_closing_remarks%20(FINAL).pdf [snippet]
- https://www.tigrisdata.com/blog/what-tigris-looks-forward-to-pytorch-conference/ [snippet]

**한국**
- https://speakerdeck.com/kakao/ifkakao24-5, /ifkakao24-31, /ifkakao24-20 [opened]
- https://speakerdeck.com/tos [opened]
- https://www.navercorp.com/media/pressReleasesDetail?seq=30627 [snippet]
- https://vllm.ai/blog/2025-09-16-vllm-meetup [snippet]

**Zenodo**
- https://zenodo.org/api/records?type=presentation&q=... [opened]

**데이터셋**
- https://github.com/IBM/document2slides [opened]
- https://arxiv.org/abs/2105.03664 [opened, PDF]
- https://doc2ppt.github.io/ [opened]
- https://arxiv.org/abs/2101.11796 [snippet]
- https://github.com/nttmdlab-nlp/SlideVQA (README, LICENSE) [opened]
- https://huggingface.co/datasets/NTT-hil-insight/SlideVQA [opened API]
- https://github.com/dondongwon/LPMDataset [opened]
- https://huggingface.co/datasets/Forceless/Zenodo10K [opened]
- https://github.com/icip-cas/PPTAgent [opened API]
- https://aclanthology.org/2025.emnlp-main.728 [opened XML abstract]
- https://github.com/showlab/Paper2Video [opened API]
- https://huggingface.co/datasets/ZaynZhu/Paper2Video [opened API]
- https://arxiv.org/abs/2510.05096 [snippet]
- https://arxiv.org/abs/2505.11604 (TSBench) [snippet]
- https://huggingface.co/blog/QuentinJG/introducing-vidore-v3 [opened]
- https://arxiv.org/html/2601.08620 [opened]
- https://huggingface.co/datasets/vidore/vidore_v3_physics [opened API]
- https://aclanthology.org/2024.acl-long.489 (M3AV) [snippet]
- https://github.com/niharshah/goldstandard-reviewer-paper-match [opened]
- https://arxiv.org/abs/2303.16750 [opened]
- https://github.com/allenai/scirepeval [opened]
- https://huggingface.co/datasets/allenai/scirepeval [opened]
- https://arxiv.org/abs/2211.13308 [opened]
- https://github.com/allenai/scidocs [opened]
- https://huggingface.co/datasets/mteb/scidocs [opened API]

**라벨링 프로토콜**
- https://arxiv.org/abs/2003.07820 (TREC DL 2019) [opened, PDF]
- https://arxiv.org/abs/2406.06519 [snippet]
- https://github.com/castorini/umbrela (prompt_templates/qrel_zeroshot_bing.yaml) [opened]
- https://arxiv.org/abs/2504.15205 [opened]
- https://arxiv.org/abs/2603.09891 (TREC 2025 RAG overview) [snippet]
- https://aclanthology.org/2023.cl-4.2 (AIS) [snippet]
- https://aclanthology.org/2023.emnlp-main.741 (FActScore) [opened XML]
- https://aclanthology.org/2023.emnlp-main.398 (ALCE) [opened XML]
- https://aclanthology.org/2024.acl-long.585 (RAGTruth) [opened XML]
- https://aclanthology.org/J08-4004 (Artstein & Poesio) [opened XML, 제목만]

**법**
- https://korea.legal/wiki/저작권법-제35조의5/ [opened]
- https://korea.legal/wiki/저작권법-제28조/ [opened]
- https://www.etnews.com/20250117000192 [snippet, 페이지 열기 실패]
- https://cblaw.net/220 [snippet]
- https://news.nate.com/view/20260331n33621 [snippet]
- https://m.news.nate.com/view/20260129n29799 [snippet]
- https://www.newsis.com/view/NISX20260226_0003527302 [opened]
- https://www.hankyung.com/article/2025121700331 [snippet]
