# ADR-002 관리 화면: 실제 삭제와 기존 API 응답 형식 유지

- 날짜: 2026-11-17
- 상태: 채택 (중간보고 데모 범위)
- 관련: `docs/superpowers/specs/2026-11-17-admin-page-design.md`

## 맥락

주최자용 관리 화면에서 호실·세션·발표·공통 일정을 지우고, 학회 인원을 내보낸다.
작성자의 전역 개발 규칙에는 "삭제는 soft delete(`is_visible: false` + status), 수정 전 history 백업"과
"API 응답은 항상 `{ is_ok, code, message, data }`"가 있다.
이 프로젝트의 DB(`001_init.sql`)는 실제 삭제와 `ON DELETE CASCADE`(27곳)로 짜여 있고,
API(`conflab_api/app.py`)와 React(`frontend/src/api.js`)는 HTTP 상태 코드와 `{"detail"}`로 동작한다.

## 결정

1. 호실·세션·발표·공통 일정은 **실제로 삭제**한다. 지우기 전에 삭제 미리 보기 API로 함께 지워질 건수
   (세션·발표·자료·참가자 일정·노트·분석)를 보여 주고 확인을 받는다.
2. 학회에서 내보내기는 역할 행만 지운다. 계정과 개인 기록(노트·일정·분석)은 남는다.
3. 관리 API도 기존 방식(HTTP 상태 코드 + `{"detail"}`)으로 응답한다.
4. 프런트엔드는 기존 코드(JavaScript React, 상태 라이브러리 없음)를 따른다. 전역 규칙의
   TypeScript·zustand·Vitest는 적용하지 않는다(규칙 공백).

## 이유

- soft delete는 모든 조회 쿼리(시간표, 내 일정, 분석, AI 게이트)에 "숨김 제외"를 넣어야 해서 데모 범위를 넘는다.
  빠뜨린 쿼리 하나가 지운 발표를 다시 보여 준다.
- 응답 형식을 관리 API만 바꾸면 한 서버에 형식이 둘이 되고, React가 두 방식을 모두 다뤄야 한다.

## 결과와 되돌릴 조건

- 지운 발표에 딸린 참가자 노트·분석은 복구할 수 없다. 화면의 확인 단계가 유일한 안전장치다.
- 실제 학회에 쓰기 전(2단계)에 soft delete로 바꿀지 다시 본다. 바꿀 때는 마이그레이션으로 `is_visible`을 더하고
  `conference.py`의 조회 함수와 `material.ai_usable_slides`에 조건을 넣는다.
