import { Link, useOutletContext, useParams } from 'react-router-dom';
import { ChevronRight, Megaphone, Plus } from 'lucide-react';
import { ws } from '../api';
import { money, PROVIDER_NAME, when } from '../format';
import { useLoad } from '../useLoad';
import { Card, Empty, ErrorState, LinkButton, Loading, PageHeader, Status } from '../ui';

export default function Campaigns() {
  const { wsId } = useParams();
  const { workspace } = useOutletContext();
  const canEdit = workspace?.role !== 'viewer';
  const { data, error, loading, reload } = useLoad(`${ws(wsId)}/campaigns`);
  const newBtn = canEdit && <LinkButton variant="primary" to={`/w/${wsId}/create`}><Plus className="h-4 w-4" aria-hidden="true" />Create an ad</LinkButton>;
  return (
    <>
      <PageHeader title="My ads" subtitle="Ads made here are created paused. An owner switches them on." action={newBtn} />
      {loading && !data && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && (data.length === 0 ? (
        <Empty icon={Megaphone} title="No ads yet" action={canEdit && newBtn}>
          The guided Facebook and Instagram ad takes about 5 minutes. We suggest everything from your website.
        </Empty>
      ) : (
        <Card padded={false}>
          <ul className="divide-y divide-stone-100">
            {data.map((d) => (
              <li key={d.id}>
                <Link to={`/w/${wsId}/campaigns/${d.id}`} className="flex items-center gap-4 px-5 py-4 hover:bg-stone-50/70">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-stone-900">{d.name}</span>
                      <Status value={d.status} />
                    </div>
                    <p className="mt-0.5 text-sm text-stone-500">
                      {PROVIDER_NAME[d.provider]} · {money(d.spec.daily_budget, d.spec.currency)} a day · made {when(d.created_at)}
                    </p>
                    {d.status === 'draft' && d.problems.length > 0 && (
                      <p className="mt-1 text-sm text-amber-800">{d.problems.length} thing{d.problems.length > 1 ? 's' : ''} to finish</p>
                    )}
                  </div>
                  <ChevronRight className="h-5 w-5 flex-none text-stone-400" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </>
  );
}
