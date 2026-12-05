import { Link, useOutletContext, useParams } from 'react-router-dom';
import { ws } from '../api';
import { money, PROVIDER_NAME, when } from '../format';
import { useLoad } from '../useLoad';
import { Card, Empty, ErrorState, Loading, PageHeader, Status, Table } from '../ui';

export default function Campaigns() {
  const { wsId } = useParams();
  const { workspace } = useOutletContext();
  const canEdit = workspace?.role !== 'viewer';
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/campaigns`);
  const newBtn = canEdit && (
    <Link to={`/w/${wsId}/campaigns/new`} className="inline-flex rounded-md bg-coral-600 px-4 py-2 text-sm font-medium text-white hover:bg-coral-700">
      New campaign
    </Link>
  );
  return (
    <>
      <PageHeader title="Campaigns" subtitle="Campaigns built here start paused. An owner turns them on." action={newBtn} />
      {loading && !data && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && (
        <Card>
          <Table
            rows={data}
            rowKey={(d) => d.id}
            empty={<Empty title="No campaigns yet">Start with a Meta lead ad or a Google Search campaign.</Empty>}
            columns={[
              { key: 'name', label: 'Campaign', render: (d) => (
                <Link className="font-medium text-stone-900 underline-offset-2 hover:underline" to={`/w/${wsId}/campaigns/${d.id}`}>{d.name}</Link>) },
              { key: 'provider', label: 'Platform', render: (d) => PROVIDER_NAME[d.provider] },
              { key: 'status', label: 'Status', render: (d) => <Status value={d.status} /> },
              { key: 'budget', label: 'Daily budget', right: true, render: (d) => money(d.spec.daily_budget, d.spec.currency) },
              { key: 'created', label: 'Created', render: (d) => <span className="whitespace-nowrap text-stone-600">{when(d.created_at)}</span> },
            ]}
          />
        </Card>
      )}
    </>
  );
}
