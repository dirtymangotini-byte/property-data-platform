import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { PriceHistory } from "../api/types";
import { compactMoney, formatDate, formatShortDate, money } from "../lib/format";

export function PriceChart({ history, rental }: { history: PriceHistory; rental: boolean }) {
  const data = history.prices
    .filter((point) => point.price_amount != null)
    .map((point) => ({
      date: point.date,
      price: point.price_amount as number,
      label: point.price,
    }));

  if (data.length === 0) {
    return <p className="note-line">No price observations are recorded for this listing.</p>;
  }

  return (
    <div
      className="chart-frame"
      role="img"
      aria-label={`${rental ? "Monthly rent" : "Asking price"} history with ${data.length} observations`}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 10, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="#262c35" vertical={false} />
          <XAxis
            dataKey="date"
            tickFormatter={(value) => formatShortDate(String(value))}
            tick={{ fill: "#6f7780", fontSize: 9, fontFamily: "IBM Plex Mono, monospace" }}
            axisLine={{ stroke: "#262c35" }}
            tickLine={false}
            minTickGap={28}
          />
          <YAxis
            tickFormatter={(value) => compactMoney(Number(value))}
            tick={{ fill: "#6f7780", fontSize: 9, fontFamily: "IBM Plex Mono, monospace" }}
            axisLine={false}
            tickLine={false}
            width={54}
            domain={["auto", "auto"]}
          />
          <Tooltip
            contentStyle={{
              background: "#181d24",
              border: "1px solid #3a434f",
              borderRadius: 2,
              color: "#e9e4da",
              fontSize: 11,
            }}
            labelStyle={{ color: "#9ba1a8", marginBottom: 4 }}
            labelFormatter={(label) => formatDate(String(label))}
            formatter={(value) => [money(Number(value)), rental ? "Monthly rent" : "Asking price"]}
          />
          <Line
            type="monotone"
            dataKey="price"
            stroke="#e0a45e"
            strokeWidth={2}
            dot={{ r: 3, fill: "#e0a45e", strokeWidth: 0 }}
            activeDot={{ r: 5, fill: "#e0a45e", strokeWidth: 0 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
