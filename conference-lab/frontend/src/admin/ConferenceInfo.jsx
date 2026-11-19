// 관리 · 학회 정보: 이름·기간·장소·주소 수정, 참가 코드 만들기·끄기
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Modal, errorText } from "./ui.jsx";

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

  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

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

  if (!f) return error ? <ErrorBox error={error} /> : <div className="center muted">불러오는 중…</div>;
  return (
    <section>
      <form className="card" onSubmit={save}>
        <h2>기본 정보</h2>
        <label>학회 이름<input required value={f.name} onChange={set("name")} /></label>
        <p className="muted small">주소: <code>#/c/{conf.slug}/</code> (만든 뒤에는 바꿀 수 없음)</p>
        <div className="grid2">
          <label>시작일<input type="date" required value={f.start_date} onChange={set("start_date")} /></label>
          <label>종료일<input type="date" required value={f.end_date} min={f.start_date} onChange={set("end_date")} /></label>
        </div>
        <label>장소<input value={f.venue} onChange={set("venue")} /></label>
        <label>주소<input value={f.address} onChange={set("address")} /></label>
        <ErrorBox error={error} />
        <div className="actions"><button type="submit" className="btn primary">저장</button></div>
      </form>

      <div className="card">
        <h2>참가 코드</h2>
        <p className="muted small">참가자가 "내 학회 → 참가 코드로 입장"에 넣으면 참가자로 등록됨 · 다시 만들면 이전 코드는 쓸 수 없음</p>
        {conf.join_code ? <p className="joincode" aria-label="참가 코드">{conf.join_code}</p> : <p className="muted">꺼져 있음</p>}
        <div className="actions">
          {conf.join_code && <button className="btn ghost danger" onClick={() => setConfirm("DELETE")}>끄기</button>}
          <button className="btn primary" onClick={() => (conf.join_code ? setConfirm("POST") : code("POST"))}>{conf.join_code ? "다시 만들기" : "코드 만들기"}</button>
        </div>
      </div>
      {confirm && (
        <Modal title={confirm === "DELETE" ? "참가 코드를 끌까요?" : "참가 코드를 새로 만들까요?"} onClose={() => setConfirm(null)}>
          <p>지금 코드 <code>{conf.join_code}</code>로는 더 이상 입장할 수 없음.</p>
          <div className="actions">
            <button className="btn ghost" onClick={() => setConfirm(null)}>취소</button>
            <button className="btn danger-fill" onClick={() => code(confirm)}>{confirm === "DELETE" ? "코드 끄기" : "새 코드 만들기"}</button>
          </div>
        </Modal>
      )}
    </section>
  );
}
