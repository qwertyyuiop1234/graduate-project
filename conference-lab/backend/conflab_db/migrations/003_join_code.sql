-- 003: 참가 코드. 주최자가 만들고, 로그인한 누구나 코드로 참가자 등록. NULL이면 꺼짐.
ALTER TABLE conference ADD COLUMN join_code TEXT;
CREATE UNIQUE INDEX conference_join_code_uq ON conference(join_code) WHERE join_code IS NOT NULL;
