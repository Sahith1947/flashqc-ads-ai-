import { useState } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../auth';
import { PROVIDER_NAME, when } from '../format';
import { useToast } from '../../context/ToastContext';
import { useLoad } from '../useLoad';
import { Button, Card, Empty, ErrorState, Field, Loading, Modal, PageHeader, Status, Table, inputClass } from '../ui';

export default function Agency() {
  const { me, refresh } = useAuth();
  const { data, error, loading, reload } = useLoad(me.is_agency_admin ? '/fq/agency/clients' : null);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [link, setLink] = useState(null);
  const { showSuccess, showError } = useToast();
  if (!me.is_agency_admin) return <Navigate to="/" replace />;

  const attention = (data || []).filter((c) => c.failed_syncs.length || c.connections.some((x) => x.status !== 'connected'));

  async function create(e) {
    e.preventDefault();
    try {
      const r = await api('/fq/workspaces', { method: 'POST', body: { name, owner_email: email || null } });
      showSuccess(`Created ${r.name}`);
      setLink(r.invite?.link || null);
      setName(''); setEmail('');
      if (!r.invite?.link) setOpen(false);
      reload(); refresh();
    } catch (err) { showError(err.message); }
  }

  return (
    <>
      <PageHeader title="Clients" subtitle="Every client workspace, its connections and any failed updates."
                  action={<Button variant="primary" onClick={() => { setOpen(true); setLink(null); }}>Add client</Button>} />
      {loading && !data && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {attention.length > 0 && (
        <Card title={`Needs attention (${attention.length})`} className="mb-6">
          <ul className="space-y-2 text-sm">
            {attention.map((c) => (
              <li key={c.id}>
                <Link className="font-medium underline" to={`/w/${c.id}/connections`}>{c.name}</Link>:{' '}
                {c.connections.filter((x) => x.status !== 'connected').map((x) => `${PROVIDER_NAME[x.provider]} ${x.status.replace('_', ' ')}`).join(', ')}
                {c.failed_syncs.map((f) => <span key={f.id} className="block text-xs text-red-800">Update failed {when(f.at)}: {f.error}</span>)}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {data && (
        <Card>
          <Table rows={data} rowKey={(c) => c.id}
            empty={<Empty title="No clients yet">Add your first client and invite its owner.</Empty>}
            columns={[
              { key: 'name', label: 'Client', render: (c) => <Link className="font-medium underline-offset-2 hover:underline" to={`/w/${c.id}`}>{c.name}</Link> },
              { key: 'meta', label: 'Meta', render: (c) => <Status value={c.connections.find((x) => x.provider === 'meta')?.status || 'not_connected'} /> },
              { key: 'google', label: 'Google', render: (c) => <Status value={c.connections.find((x) => x.provider === 'google')?.status || 'not_connected'} /> },
              { key: 'people', label: 'People', right: true, render: (c) => `${c.members}${c.pending_invites ? ` (+${c.pending_invites} invited)` : ''}` },
              { key: 'sync', label: 'Last update', render: (c) => <span className="whitespace-nowrap text-stone-600">{when(c.connections.map((x) => x.last_sync_at).filter(Boolean).sort().at(-1))}</span> },
            ]} />
        </Card>
      )}
      {open && (
        <Modal title="Add a client" onClose={() => setOpen(false)}>
          {link ? (
            <>
              <p className="mb-2 text-sm">Client created. Email sending isn’t set up here, so send this invite link to the owner (valid 7 days):</p>
              <code className="block break-all rounded bg-stone-100 p-2 text-xs">{link}</code>
              <div className="mt-4 flex justify-end"><Button onClick={() => setOpen(false)}>Done</Button></div>
            </>
          ) : (
            <form onSubmit={create}>
              <Field label="Business name" htmlFor="cn"><input id="cn" required className={inputClass} value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label="Owner’s email" htmlFor="ce" hint="They’ll get an invite to set up the workspace and connect their ad accounts.">
                <input id="ce" type="email" className={inputClass} value={email} onChange={(e) => setEmail(e.target.value)} />
              </Field>
              <div className="flex justify-end gap-2">
                <Button type="button" onClick={() => setOpen(false)}>Cancel</Button>
                <Button variant="primary" type="submit" disabled={name.trim().length < 2}>Create client</Button>
              </div>
            </form>
          )}
        </Modal>
      )}
    </>
  );
}
