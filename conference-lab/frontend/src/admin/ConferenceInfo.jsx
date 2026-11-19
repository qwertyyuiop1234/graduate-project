// 관리 · 학회 정보: 이름·기간·장소·주소 수정, 참가 코드 만들기·끄기
import { useEffect, useState } from "react";
import { Heading } from "@astryxdesign/core/Heading";
import { Text } from "@astryxdesign/core/Text";
import { Button } from "@astryxdesign/core/Button";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { TextInput } from "@astryxdesign/core/TextInput";
import { DateInput } from "@astryxdesign/core/DateInput";
import { AlertDialog } from "@astryxdesign/core/AlertDialog";
import { api } from "../api.js";
import { ErrorBanner, errorText } from "./ui.jsx";

const FIELDS = ["name", "start_date", "end_date", "venue", "address"];

export default function ConferenceInfo({ slug, notify, onChanged }) {
  const [conf, setConf] = useState(null);
  const [f, setF] = useState(null);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(null); // "DELETE" | "POST": 지금 코드가 있을 때 끄기·새로 만들기 전에 확인

  const load = async () => {
    try {
      const c = await api("GET", `/api/admin/${slug}`);
      setConf(c);
      setF(Object.fromEntries(FIELDS.map((k) => [k, c[k] || ""])));
    } catch (e) {
      setError(errorText(e));
    }
  };
  useEffect(() => {
    void load();
  }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v ?? "" }));

  const save = async (e) => {
    e.preventDefault();
    try {
      await api("PUT", `/api/admin/${slug}`, { ...f, venue: f.venue || null, address: f.address || null });
      setError("");
      notify("학회 정보를 저장했어요");
      await load();
      await onChanged();
    } catch (err) {
      setError(errorText(err));
    }
  };

  const code = async (method) => {
    setConfirm(null);
    try {
      const r = await api(method, `/api/admin/${slug}/join-code`);
      setConf({ ...conf, join_code: r.join_code });
      notify(r.join_code ? "새 참가 코드를 만들었어요. 이전 코드는 더 이상 쓸 수 없어요" : "참가 코드를 껐어요");
    } catch (err) {
      notify(errorText(err), "error");
    }
  };

  if (!f) return error ? <ErrorBanner error={error} /> : <div className="adm-skel" role="status" aria-label="불러오는 중"><Skeleton height={240} /><Skeleton height={120} /></div>;
  return (
    <div className="v4-stack">
      <form className="adm-card adm-form" onSubmit={save} aria-labelledby="adm-info-h">
        <Heading level={2} id="adm-info-h">기본 정보</Heading>
        <TextInput label="학회 이름" isRequired required value={f.name} onChange={set("name")} width="100%" />
        <Text type="supporting">주소: <code className="adm-code">#/c/{conf.slug}/</code> (서버가 만든 주소 · 바꿀 수 없음 · 멤버만 들어올 수 있음)</Text>
        <div className="adm-grid2">
          <DateInput label="시작일" isRequired value={f.start_date || undefined} onChange={set("start_date")} width="100%" />
          <DateInput label="종료일" isRequired value={f.end_date || undefined} min={f.start_date || undefined} onChange={set("end_date")} width="100%" />
        </div>
        <TextInput label="장소" value={f.venue} onChange={set("venue")} width="100%" />
        <TextInput label="주소" value={f.address} onChange={set("address")} width="100%" />
        <ErrorBanner error={error} />
        <div className="adm-actions"><Button type="submit" variant="primary" label="저장" /></div>
      </form>

      <section className="adm-card adm-form" aria-labelledby="adm-code-h">
        <div className="adm-head">
          <Heading level={2} id="adm-code-h">참가 코드</Heading>
          <Text type="supporting">참가자가 "내 학회 → 참가 코드로 입장"에 넣으면 참가자로 등록됨 · 다시 만들면 이전 코드는 쓸 수 없음</Text>
        </div>
        {conf.join_code ? <p className="adm-joincode" aria-label="참가 코드">{conf.join_code}</p> : <p className="adm-empty">꺼져 있음</p>}
        <div className="adm-actions">
          {conf.join_code && <Button variant="ghost" label="끄기" onClick={() => setConfirm("DELETE")} />}
          <Button variant="primary" label={conf.join_code ? "다시 만들기" : "코드 만들기"} onClick={() => (conf.join_code ? setConfirm("POST") : code("POST"))} />
        </div>
      </section>
      <AlertDialog isOpen={!!confirm} onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm === "DELETE" ? "참가 코드를 끌까요?" : "참가 코드를 새로 만들까요?"}
        description={`지금 코드 ${conf.join_code || ""}로는 더 이상 입장할 수 없음.`}
        cancelLabel="취소" actionLabel={confirm === "DELETE" ? "코드 끄기" : "새 코드 만들기"} onAction={() => code(confirm)} />
    </div>
  );
}
