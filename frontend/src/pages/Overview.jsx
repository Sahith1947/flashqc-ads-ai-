import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { LayoutDashboard, Target, TrendingUp, Music2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { BarChart, Bar, Cell, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import PerformanceTable from '../components/PerformanceTable';
import OptimizationPanel from '../components/OptimizationPanel';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';

const PLATFORM_COLORS = {
    meta: '#1877F2',
    google: '#F59E0B',
    tiktok: '#111827',
};

const PLATFORM_LABELS = {
    meta: 'Meta',
    google: 'Google Ads',
    tiktok: 'TikTok Ads',
};

const AD_PROVIDERS = [
    { name: 'Meta Ads', api: 'facebook', page: '/facebook-campaigns', icon: Target },
    { name: 'Google Ads', api: 'google-ads', page: '/google-ads', icon: TrendingUp },
    { name: 'TikTok Ads', api: 'tiktok-ads', page: '/tiktok-ads', icon: Music2 },
];

function ClientConnections() {
    const { authFetch } = useAuth();
    const [accounts, setAccounts] = useState({});
    const [busy, setBusy] = useState('');
    const [message, setMessage] = useState('');
    const clientLink = new URL('/', window.location.origin).href;

    useEffect(() => {
        let active = true;
        AD_PROVIDERS.forEach(async ({ api }) => {
            let account = null;
            try {
                const response = await authFetch(`${API_URL}/${api}/connection`);
                if (response.ok) account = await response.json();
            } catch {
                // A provider can be unavailable while the others are working.
            }
            if (active) setAccounts(current => ({ ...current, [api]: account }));
        });
        return () => { active = false; };
    }, [authFetch]);

    async function connect({ api, name }) {
        setBusy(api);
        setMessage('');
        try {
            const response = await authFetch(`${API_URL}/${api}/oauth/start`);
            const data = await response.json();
            if (!response.ok || !data.oauth_url) {
                throw new Error(typeof data.detail === 'string' ? data.detail : 'Please try again or contact your agency.');
            }
            window.location.assign(data.oauth_url);
        } catch (error) {
            setMessage(`${name} could not connect. ${error.message}`);
            setBusy('');
        }
    }

    async function copyLink() {
        try {
            await navigator.clipboard.writeText(clientLink);
            setMessage('Link copied. Ask your client to sign in with their own workspace login.');
        } catch {
            setMessage(`Client sign-in link: ${clientLink}`);
        }
    }

    return (
        <section className="rounded-xl border border-gray-200 bg-white p-5 space-y-4">
            <div className="flex flex-wrap justify-between items-start gap-3">
                <div>
                    <h2 className="text-lg font-bold text-gray-900">Your ad accounts</h2>
                    <p className="text-sm text-gray-600">Choose a platform, sign in there, and select the ad account you manage.</p>
                </div>
                <button type="button" onClick={copyLink} className="text-sm font-medium text-amber-800 underline">Copy client sign-in link</button>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
                {AD_PROVIDERS.map(provider => {
                    const { api, name, icon: Icon, page } = provider;
                    const account = accounts[api];
                    const status = account === undefined ? 'Checking connection…' : account === null ? 'Status unavailable' :
                        account.connected ? account.account_name || 'Connected' : 'Not connected';
                    return (
                        <div key={api} className="rounded-lg border p-4 space-y-2">
                            <h3 className="flex items-center gap-2 font-semibold"><Icon size={18} />{name}</h3>
                            <p className="text-sm text-gray-600">{status}</p>
                            {account?.connected ? (
                                <Link to={page} className="text-sm font-medium text-amber-800 underline">Manage account</Link>
                            ) : (
                                <button type="button" disabled={Boolean(busy) || account === undefined} onClick={() => connect(provider)}
                                    className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
                                    {busy === api ? 'Opening…' : `Connect ${name}`}
                                </button>
                            )}
                        </div>
                    );
                })}
            </div>
            {message && <p role="status" className="text-sm text-gray-700">{message}</p>}
        </section>
    );
}

const OVERVIEW_COLUMNS = [
    { key: 'platform', label: 'Platform', numeric: false, format: (v) => PLATFORM_LABELS[v] || v },
    { key: 'campaign_name', label: 'Campaign', numeric: false },
    { key: 'impressions', label: 'Impressions', numeric: true },
    { key: 'clicks', label: 'Clicks', numeric: true },
    { key: 'spend', label: 'Spend', numeric: true, format: (v) => `$${Number(v).toFixed(2)}` },
    { key: 'conversions', label: 'Conversions', numeric: true },
    { key: 'cpa', label: 'CPA', numeric: true, format: (v) => (v == null ? '—' : `$${Number(v).toFixed(2)}`) },
];

/**
 * Combined Meta + Google Ads landing page (Sprint 2). Rows come pre-normalized
 * from GET /api/v1/overview -- this component only aggregates spend-by-platform
 * for the chart and renders the flat table. If a platform isn't connected, its
 * `errors` entry is shown as an inline notice instead of hiding the whole page.
 */
export default function Overview() {
    const { authFetch } = useAuth();
    const { showError } = useToast();

    const [campaigns, setCampaigns] = useState([]);
    const [errors, setErrors] = useState({});
    const [loading, setLoading] = useState(true);
    const [datePreset, setDatePreset] = useState('last_30d');

    const loadOverview = useCallback(async () => {
        setLoading(true);
        try {
            const response = await authFetch(`${API_URL}/overview?date_preset=${datePreset}`);
            if (response.ok) {
                const data = await response.json();
                setCampaigns(data.campaigns || []);
                setErrors(data.errors || {});
            } else {
                const error = await response.json().catch(() => ({}));
                showError(error.detail || 'Failed to load overview');
            }
        } catch (error) {
            showError('Failed to load overview');
        } finally {
            setLoading(false);
        }
    }, [authFetch, datePreset, showError]);

    useEffect(() => {
        loadOverview();
    }, [loadOverview]);

    const spendByPlatform = useMemo(() => {
        const totals = {};
        for (const row of campaigns) {
            totals[row.platform] = (totals[row.platform] || 0) + (row.spend || 0);
        }
        return Object.entries(totals).map(([platform, spend]) => ({
            platform: PLATFORM_LABELS[platform] || platform,
            spend: Number(spend.toFixed(2)),
            fill: PLATFORM_COLORS[platform] || '#9CA3AF',
        }));
    }, [campaigns]);

    const errorEntries = Object.entries(errors).filter(([, message]) => !!message);

    return (
        <div className="max-w-6xl mx-auto space-y-4 sm:space-y-6">
            <div>
                <h1 className="text-2xl sm:text-3xl font-bold text-gray-900 mb-1 sm:mb-2 flex items-center gap-3">
                    <LayoutDashboard size={28} className="text-amber-600 sm:hidden" />
                    <LayoutDashboard size={32} className="text-amber-600 hidden sm:block" />
                    Overview
                </h1>
                <p className="text-sm sm:text-base text-gray-600">Meta and Google Ads campaign performance, side by side</p>
            </div>

            <ClientConnections />

            {errorEntries.length > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 space-y-1">
                    {errorEntries.map(([platform, message]) => (
                        <p key={platform} className="text-sm text-amber-800">
                            <span className="font-semibold">{PLATFORM_LABELS[platform] || platform}:</span> {message}
                        </p>
                    ))}
                </div>
            )}

            <OptimizationPanel />

            {!loading && spendByPlatform.length > 0 && (
                <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6">
                    <h2 className="text-sm font-semibold text-gray-700 mb-4">Spend by platform</h2>
                    <ResponsiveContainer width="100%" height={240}>
                        <BarChart data={spendByPlatform}>
                            <CartesianGrid strokeDasharray="3 3" vertical={false} />
                            <XAxis dataKey="platform" />
                            <YAxis tickFormatter={(v) => `$${v}`} />
                            <Tooltip formatter={(value) => [`$${value}`, 'Spend']} />
                            <Legend />
                            <Bar dataKey="spend" name="Spend" radius={[4, 4, 0, 0]}>
                                {spendByPlatform.map((entry) => (
                                    <Cell key={entry.platform} fill={entry.fill} />
                                ))}
                            </Bar>
                        </BarChart>
                    </ResponsiveContainer>
                </div>
            )}

            <PerformanceTable
                rows={campaigns.map((row, index) => ({ ...row, id: `${row.platform}-${index}` }))}
                columns={OVERVIEW_COLUMNS}
                loading={loading}
                datePreset={datePreset}
                onDatePresetChange={setDatePreset}
                emptyMessage={campaigns.length === 0 ? '' : 'No campaigns in this date range.'}
            />
        </div>
    );
}
