# 가상 연구자 목업 프로필

실제 사람이 아닌 가상 인물이다. 실제 연구자 프로필은 `eval/profiles/`(커밋 금지)에 둔다.

- 형식은 `eval/test_profile.json`(p00)과 같고 `prototype/conflab/profiles.py`의 `load_profiles`를 통과한다.
- `synthetic`, `persona`, `expected`는 목업용 추가 필드이며 코드는 읽지 않는다.
- `expected`는 작성자가 제목만 보고 적은 예상이다. **정답 라벨이 아니므로 평가 수치로 쓰지 않는다.**
- `consent.llm`은 가상 인물이라 true로 두었다(Gemini 게이트 통과용). judge·b2는 팀 결정 전이라 false.

| ID | 인물 | 주제 | 고른 덱 | 확인할 점 |
|---|---|---|---|---|
| m01 | 분산 LLM 서빙 시스템 엔지니어 (기업 연구소) | disaggregated LLM serving / prefill-decode separation | mooncake-fast25, ppd-icml26, dejavu-icml24 | 정상 (주제 일치) |
| m02 | 스토리지 시스템 박사과정 | tiered storage for LLM inference state | impress-fast25, mooncake-fast25, 3lcache-fast25 | 함정 발표가 오히려 관련 있을 수 있음 (3L-Cache·StreamCache는 스토리지 캐시) |
| m03 | 멀티 에이전트 프레임워크 개발자 (석사과정) | multi-agent LLM orchestration latency | flashagents-mlsys26, sessionaware-neurips25, hippocampus-mlsys26 | 정상 |
| m04 | 파라미터 효율 미세조정(LoRA) 연구자 | serving many LoRA adapters on one base model | lragent-icml26, batchllm-mlsys26, epic-icml25 | 관련 발표가 1개뿐인 좁은 주제 |
| m05 | 모델 아키텍처 연구자 (Mamba·하이브리드 모델) | hybrid attention-SSM language models | marconi-mlsys25, infinigen-osdi24, contextpilot-mlsys26 | 관련 발표가 1개뿐, 나머지는 주변 주제 |
| m06 | RAG 시스템 연구자 | retrieval-augmented generation efficiency | epic-icml25, kvlink-neurips25, cacheslide-fast26 | 정상 (p00과 겹치지만 관점이 다름) |
| m07 | 장문맥 추론 최적화 연구자 | long-context inference memory reduction | infinigen-osdi24, contextpilot-mlsys26, impress-fast25 | 'eviction' 단어가 함정 발표(3L-Cache)와 겹침 |
| m08 | 웹 캐싱·CDN 연구자 (LLM 분야 밖) | web caching and content delivery | cachecatalyst-nsdi26, 3lcache-fast25, streamcache-atc24 | 함정 발표가 정답인 사람 — 'cache'만 겹치는 LLM 발표를 위로 올리면 안 됨 |
| m09 | LLM 앱 개발자 (스타트업, API 비용 최적화) | reducing LLM API cost with prompt caching | gencache-neurips25, spanqueries-mlsys26, batchllm-mlsys26 | 시스템보다 응용 쪽 관점 |
| m10 | 학부 연구생 (한국어로만 작성, 주제가 막연함) | LLM을 빠르게 돌리는 방법 | mooncake-fast25, cacheslide-fast26, batchllm-mlsys26 | 한국어 키워드 → kw 질의 경고, 막연한 프로필의 추천 품질 확인. queries.kw를 일부러 비워 둠 |
| m11 | 의료 영상 컴퓨터 비전 연구자 (관련 발표 없음) | medical image segmentation | 없음 | 관련 발표가 하나도 없는 경우 — 추천이 억지로 이유를 만들지 않는지 확인 (decks 비움) |
