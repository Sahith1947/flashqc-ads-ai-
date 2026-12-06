import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom';
import { BarChart3, Building2, CreditCard, House, Landmark, Lightbulb, LogOut, Megaphone, Menu, Plug, Plus, Store, Users, X, Zap } from 'lucide-react';
import { useAuth } from './auth';
import { Logo } from './Brand';

const MAIN = [
  ['', 'Home', House],
  ['campaigns', 'My ads', Megaphone],
  ['reports', 'Results', BarChart3],
  ['insights', 'Insights', Lightbulb],
  ['business', 'My business', Store],
];
const SETTINGS = [
  ['connections', 'Ad accounts', Plug],
  ['automation', 'Alerts & automation', Zap],
  ['team', 'Team', Users],
  ['billing', 'Plan & billing', CreditCard],
];

const PLAN_LABEL = { free: 'Free', growth: 'Growth', pro: 'Pro' };

function NavItem({ to, label, icon: Icon, end }) {
  return (
    <NavLink end={end} to={to}
             className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition-colors ${
               isActive ? 'bg-white font-medium text-stone-900 shadow-card ring-1 ring-stone-200' : 'text-stone-600 hover:bg-stone-200/50 hover:text-stone-900'}`}>
      {Icon && <Icon className="h-[18px] w-[18px] flex-none" aria-hidden="true" />}
      {label}
    </NavLink>
  );
}

function Sidebar({ me, wsId, current, onSignOut }) {
  const navigate = useNavigate();
  const many = me.workspaces.length > 1 || me.is_agency_admin;
  return (
    <div className="flex h-full flex-col gap-6 px-3 py-5">
      <Logo className="px-3 text-[17px]" />
      {many ? (
        <label className="block px-1">
          <span className="mb-1 block px-2 text-xs font-medium text-stone-500">Business</span>
          <select className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm shadow-sm"
                  value={wsId || ''} onChange={(e) => navigate(e.target.value ? `/w/${e.target.value}` : '/agency')}>
            {me.is_agency_admin && <option value="">All clients</option>}
            {me.workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
        </label>
      ) : current && <p className="px-3 text-sm font-medium text-stone-700">{current.name}</p>}
      {current && (
        <NavLink to={`/w/${wsId}/billing`} className="-mt-3 px-3 text-xs text-stone-500 hover:text-stone-800">
          {PLAN_LABEL[current.plan] || 'Free'} plan{current.plan === 'free' ? ' · Upgrade' : ''}
        </NavLink>
      )}

      {wsId && (
        <NavLink to={`/w/${wsId}/create`}
                 className="mx-1 flex items-center justify-center gap-2 rounded-lg bg-coral-600 px-4 py-2.5 text-[15px] font-medium text-white shadow-sm hover:bg-coral-700">
          <Plus className="h-4 w-4" aria-hidden="true" /> Create an ad
        </NavLink>
      )}

      <nav aria-label="Main" className="flex flex-1 flex-col gap-6">
        {wsId && (
          <ul className="space-y-0.5">
            {MAIN.map(([p, l, I]) => <li key={l}><NavItem end={p === ''} to={`/w/${wsId}${p ? `/${p}` : ''}`} label={l} icon={I} /></li>)}
          </ul>
        )}
        {wsId && (
          <div>
            <p className="mb-1 px-3 text-xs font-medium text-stone-500">Settings</p>
            <ul className="space-y-0.5">
              {SETTINGS.map(([p, l, I]) => <li key={l}><NavItem to={`/w/${wsId}/${p}`} label={l} icon={I} /></li>)}
            </ul>
          </div>
        )}
        {me.is_agency_admin && (
          <div>
            <p className="mb-1 px-3 text-xs font-medium text-stone-500">Agency</p>
            <ul className="space-y-0.5">
              <li><NavItem to="/agency" label="All clients" icon={Building2} /></li>
              <li><NavItem to="/admin/billing" label="Billing & revenue" icon={Landmark} /></li>
            </ul>
          </div>
        )}
      </nav>

      <div className="border-t border-stone-200 px-3 pt-4">
        <p className="truncate text-sm text-stone-700" title={me.user.email}>{me.user.email}</p>
        <button className="mt-2 inline-flex items-center gap-2 text-sm text-stone-600 hover:text-stone-900" onClick={onSignOut}>
          <LogOut className="h-4 w-4" aria-hidden="true" /> Sign out
        </button>
      </div>
    </div>
  );
}

export default function Layout() {
  const { me, signOut } = useAuth();
  const { wsId } = useParams();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const [openedAt, setOpenedAt] = useState(loc.pathname);
  if (open && openedAt !== loc.pathname) setOpen(false); // close the menu after navigating
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open]);
  const current = me.workspaces.find((w) => w.id === wsId);
  const demo = me.demo_mode || current?.is_demo;
  const side = <Sidebar me={me} wsId={wsId} current={current} onSignOut={signOut} />;

  return (
    <div className="min-h-screen bg-canvas text-stone-900">
      {demo && (
        <div className="bg-stone-900 px-4 py-2 text-center text-xs text-white">
          Demo mode: every account, number and campaign here is made up. Nothing is sent to Meta or Google.
        </div>
      )}
      <div className="lg:flex">
        <aside className="hidden w-64 flex-none border-r border-stone-200 lg:block">
          <div className="sticky top-0 h-screen overflow-y-auto">{side}</div>
        </aside>

        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-stone-200 bg-canvas/95 px-4 py-3 backdrop-blur lg:hidden">
          <button type="button" aria-label="Open menu" aria-expanded={open} onClick={() => { setOpen(true); setOpenedAt(loc.pathname); }}
                  className="-ml-2 rounded-lg p-2 text-stone-700 hover:bg-stone-200/60">
            <Menu className="h-5 w-5" aria-hidden="true" />
          </button>
          <Logo className="text-[15px]" />
          {wsId ? (
            <NavLink to={`/w/${wsId}/create`} aria-label="Create an ad" className="-mr-1 rounded-lg bg-coral-600 p-2 text-white">
              <Plus className="h-5 w-5" aria-hidden="true" />
            </NavLink>
          ) : <span className="w-9" />}
        </header>

        {open && (
          <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
            <div className="absolute inset-0 bg-stone-900/40" onClick={() => setOpen(false)} />
            <div className="absolute inset-y-0 left-0 w-72 max-w-[85%] overflow-y-auto bg-canvas shadow-lift">
              <button type="button" aria-label="Close menu" onClick={() => setOpen(false)}
                      className="absolute right-3 top-4 rounded-lg p-1.5 text-stone-600 hover:bg-stone-200/60">
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
              {side}
            </div>
          </div>
        )}

        <main className="min-w-0 flex-1">
          <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-10 lg:py-10">
            <Outlet context={{ workspace: current }} />
          </div>
        </main>
      </div>
    </div>
  );
}
