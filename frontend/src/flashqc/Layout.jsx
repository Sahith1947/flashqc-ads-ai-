import { NavLink, Outlet, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from './auth';

const NAV = [
  ['', 'Overview'],
  ['campaigns', 'Campaigns'],
  ['reports', 'Reports'],
  ['connections', 'Connections'],
  ['automation', 'Automation'],
  ['team', 'Team'],
];

export default function Layout() {
  const { me, signOut } = useAuth();
  const { wsId } = useParams();
  const navigate = useNavigate();
  const current = me.workspaces.find((w) => w.id === wsId);
  const demo = me.demo_mode || current?.is_demo;

  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      {demo && (
        <div className="bg-stone-900 px-4 py-2 text-center text-xs text-white">
          Demo mode: every account, number and campaign here is simulated. Nothing is sent to Meta or Google.
        </div>
      )}
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <a href="/" className="text-base font-semibold text-stone-900">
            FlashQC <span className="text-coral-700">Digi Ads</span>
          </a>
          {me.workspaces.length > 1 || me.is_agency_admin ? (
            <label className="flex items-center gap-2 text-sm">
              <span className="sr-only sm:not-sr-only text-stone-600">Client</span>
              <select
                className="max-w-[14rem] rounded-md border border-stone-300 bg-white px-2 py-1.5 text-sm"
                value={wsId || ''}
                onChange={(e) => navigate(e.target.value ? `/w/${e.target.value}` : '/agency')}
              >
                {me.is_agency_admin && <option value="">All clients</option>}
                {me.workspaces.map((w) => (
                  <option key={w.id} value={w.id}>{w.name}</option>
                ))}
              </select>
            </label>
          ) : (
            current && <span className="text-sm text-stone-600">{current.name}</span>
          )}
          <div className="ml-auto flex items-center gap-4 text-sm">
            <span className="hidden text-stone-600 md:inline">{me.user.email}</span>
            <button className="text-stone-700 underline underline-offset-2" onClick={signOut}>Sign out</button>
          </div>
        </div>
        {wsId && (
          <nav aria-label="Workspace" className="mx-auto max-w-6xl overflow-x-auto px-2">
            <ul className="flex gap-1 whitespace-nowrap text-sm">
              {NAV.map(([path, label]) => (
                <li key={label}>
                  <NavLink
                    end={path === ''}
                    to={`/w/${wsId}${path ? `/${path}` : ''}`}
                    className={({ isActive }) =>
                      `block border-b-2 px-3 py-2.5 ${isActive ? 'border-coral-600 font-medium text-stone-900' : 'border-transparent text-stone-600 hover:text-stone-900'}`
                    }
                  >
                    {label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet context={{ workspace: current }} />
      </main>
    </div>
  );
}
