import { useState } from "react";
import { api, date, link, query, useRequest } from "./api";
import { Banner, Field, Loading, Tag } from "./ui";

export function TaskLetterVerifiers({ row, writable, revision, onSaved }) {
  const endpoint = "/task-letters/" + row.id + "/verifiers";
  const { data, error, loading } = useRequest(endpoint, revision);
  const [assignment, setAssignment] = useState("");
  const [failure, setFailure] = useState("");
  const [saving, setSaving] = useState(false);
  async function change(assignmentId, remove = false) {
    setSaving(true);
    setFailure("");
    try {
      if (remove) {
        await api(endpoint + "/" + assignmentId + query({ version: row.version }), { method: "DELETE" });
      } else {
        await api(endpoint, { method: "POST", body: { assignment_id: Number(assignmentId), version: row.version } });
        setAssignment("");
      }
      onSaved();
    } catch (event) {
      setFailure(event.message);
    } finally {
      setSaving(false);
    }
  }
  return <section className="related stack">
    <h3>Verifikator</h3>
    {(failure || error) && <Banner tone="error">{failure || error}</Banner>}
    {loading && !data && <Loading />}
    {data?.selected.length > 0 && <ul className="attachment-list">
      {data.selected.map(person => <li key={person.id}>
        <span>{person.name} · {person.assignment_role} <Tag value={person.status} /></span>
        {writable && <button type="button" className="text-link" disabled={saving || loading}
          onClick={() => change(person.id, true)} aria-label={"Lepas " + person.name}>Lepas</button>}
      </li>)}
    </ul>}
    {data?.selected.length === 0 && <p className="muted">Belum ada verifikator.</p>}
    {writable && data?.candidates.length > 0 && <form className="button-row" onSubmit={event => {
      event.preventDefault();
      if (assignment) change(assignment);
    }}>
      <Field label="Penugasan verifikator"><select value={assignment} onChange={event => setAssignment(event.target.value)}>
        <option value="">Pilih penugasan</option>
        {data.candidates.map(person => <option key={person.id} value={person.id}>
          {person.name} · {person.assignment_role} · {date(person.start_on)}–{date(person.end_on)} · {person.status}
        </option>)}
      </select></Field>
      <button className="button secondary" disabled={!assignment || saving || loading}>Tambah verifikator</button>
    </form>}
    {writable && data?.candidates.length === 0 && <a className="text-link" href={link("assignments", {
      tab: "assignments", f_order_id: row.order_id,
    })}>Buka penugasan order</a>}
  </section>;
}
