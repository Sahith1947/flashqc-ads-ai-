import { useState } from 'react';
import { useOutletContext, useParams } from 'react-router-dom';
import { api, ws } from '../api';
import { useToast } from '../../context/ToastContext';
import { useAuth } from '../auth';
import { useLoad } from '../useLoad';
import { when } from '../format';
import { Button, Card, ErrorState, Field, Loading, PageHeader, Table, inputClass } from '../ui';

const ROLE_HELP = {
  owner: 'Connects accounts, invites people, turns campaigns on, approves budget increases.',
  editor: 'Builds and publishes paused campaigns, lowers budgets, updates data.',
  viewer: 'Sees results and reports.',
};

export default function Team() {
  const { wsId } = useParams();
  const { workspace } = useOutletContext();
  const { me } = useAuth();
  const isOwner = workspace?.role === 'owner';
  const members = useLoad(`${ws(wsId)}/members`);
  const auditLog = useLoad(isOwner ? `${ws(wsId)}/audit` : null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('viewer');
  const [link, setLink] = useState(null);
  const { showSuccess, showError } = useToast();

  async function invite(e) {
    e.preventDefault();
    try {
      const r = await api(`${ws(wsId)}/invites`, { method: 'POST', body: { email, role } });
      setEmail('');
      setLink(r.link);
      showSuccess(r.emailed ? `Invite emailed to ${r.email}` : 'Invite created');
      members.reload();
    } catch (err) { showError(err.message); }
  }
  const act = (path, method, body) => api(`${ws(wsId)}${path}`, { method, body }).then(members.reload, (e) => showError(e.message));

  return (
    <>
      <PageHeader title="Team" subtitle={isOwner ? 'Invite people from your business and choose what they can do.' : null} />
      {isOwner && (
        <Card title="Invite someone" className="mb-6">
          <form onSubmit={invite} className="grid gap-x-3 sm:grid-cols-[1fr_10rem_auto] sm:items-end">
            <Field label="Email" htmlFor="ie"><input id="ie" type="email" required className={inputClass} value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
            <Field label="Role" htmlFor="ir">
              <select id="ir" className={inputClass} value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="viewer">Viewer</option><option value="editor">Editor</option><option value="owner">Owner</option>
              </select>
            </Field>
            <Button variant="primary" type="submit" className="mb-4" disabled={!email}>Send invite</Button>
          </form>
          <p className="text-xs text-stone-600">{ROLE_HELP[role]}</p>
          {link && (
            <p className="mt-3 rounded border border-amber-300 bg-amber-50 p-2 text-xs">
              Email sending isn’t set up here, so share this link with them directly (valid 7 days):<br /><code className="break-all">{link}</code>
            </p>
          )}
        </Card>
      )}
      <Card title="People" className="mb-6">
        {members.loading && !members.data && <Loading />}
        {members.error && <ErrorState message={members.error} />}
        {members.data && (
          <Table rows={members.data.members} rowKey={(m) => m.id} columns={[
            { key: 'email', label: 'Email', render: (m) => <>{m.email}{m.email === me.user.email && <span className="text-stone-500"> (you)</span>}</> },
            { key: 'role', label: 'Role', render: (m) => isOwner ? (
              <select aria-label={`Role for ${m.email}`} className="rounded border border-stone-300 px-2 py-1 text-sm" value={m.role}
                      onChange={(e) => act(`/members/${m.id}`, 'PATCH', { role: e.target.value })}>
                <option value="viewer">Viewer</option><option value="editor">Editor</option><option value="owner">Owner</option>
              </select>) : <span className="capitalize">{m.role}</span> },
            ...(isOwner ? [{ key: 'x', label: '', right: true, render: (m) => <Button variant="link" onClick={() => act(`/members/${m.id}`, 'DELETE')}>Remove</Button> }] : []),
          ]} />
        )}
        {members.data?.invites?.length > 0 && (
          <div className="mt-4 border-t border-stone-100 pt-3">
            <h3 className="mb-2 text-sm font-medium">Pending invites</h3>
            <ul className="space-y-1 text-sm">
              {members.data.invites.map((i) => (
                <li key={i.id} className="flex flex-wrap justify-between gap-2">
                  <span>{i.email} · <span className="capitalize">{i.role}</span>{i.expired && <span className="text-red-700"> · expired</span>}</span>
                  <Button variant="link" onClick={() => act(`/invites/${i.id}`, 'DELETE')}>Cancel invite</Button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>
      {isOwner && (
        <Card title="Activity log">
          {auditLog.loading && <Loading />}
          {auditLog.data && (
            <Table rows={auditLog.data} rowKey={(e) => e.id} columns={[
              { key: 'at', label: 'When', render: (e) => <span className="whitespace-nowrap">{when(e.at)}</span> },
              { key: 'actor', label: 'Who' },
              { key: 'action', label: 'What', render: (e) => e.action.replaceAll('_', ' ').replace('.', ': ') },
              { key: 'detail', label: 'Details', render: (e) => <span className="text-xs text-stone-600">{[e.provider, e.target_id, ...Object.entries(e.detail || {}).map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`)].filter(Boolean).join(' · ')}</span> },
            ]} />
          )}
        </Card>
      )}
    </>
  );
}
