import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

const short = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });

function Tip({ active, payload, format, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs shadow-lift">
      <p className="text-stone-500">{short(label)}</p>
      <p className="tabular mt-0.5 font-medium text-stone-900">{format(payload[0].value)}</p>
    </div>
  );
}

// One measure per chart (never two y-axes). Hover shows the exact value; a
// table view gives the same numbers without the chart.
export default function DailyChart({ title, data, dataKey, format, color = '#c4452d' }) {
  const [table, setTable] = useState(false);
  const total = data.reduce((s, d) => s + Number(d[dataKey] || 0), 0);
  return (
    <figure className="min-w-0">
      <figcaption className="mb-2 flex items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-stone-900">{title}</span>
        <button type="button" className="text-xs text-stone-500 underline underline-offset-2 hover:text-stone-800"
                onClick={() => setTable((t) => !t)}>{table ? 'Show chart' : 'Show as table'}</button>
      </figcaption>
      {table ? (
        <div className="max-h-48 overflow-y-auto rounded-lg border border-stone-200">
          <table className="w-full text-xs">
            <thead><tr className="text-left text-stone-500"><th className="px-3 py-1.5 font-medium">Day</th><th className="px-3 py-1.5 text-right font-medium">{title}</th></tr></thead>
            <tbody>{data.map((d) => (
              <tr key={d.date} className="border-t border-stone-100"><td className="px-3 py-1">{short(d.date)}</td><td className="tabular px-3 py-1 text-right">{format(d[dataKey])}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : (
        <div className="h-40" role="img" aria-label={`${title} per day, ${data.length} days, total ${format(total)}`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: 0 }} barCategoryGap={2}>
              <CartesianGrid vertical={false} stroke="#e7e5e4" />
              <XAxis dataKey="date" tickFormatter={short} tick={{ fontSize: 11, fill: '#78716c' }} tickLine={false}
                     axisLine={{ stroke: '#d6d3d1' }} minTickGap={24} />
              <YAxis width={44} tick={{ fontSize: 11, fill: '#78716c' }} tickLine={false} axisLine={false}
                     tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : v)} allowDecimals={false} />
              <Tooltip content={<Tip format={format} />} cursor={{ fill: '#f5f5f4' }} />
              <Bar dataKey={dataKey} fill={color} radius={[4, 4, 0, 0]} maxBarSize={18} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </figure>
  );
}
