import { useState } from "react";
import { scorePair } from "./intervention-effects";
import { dimensions, sources } from "./types";
import type { ActionItem, Dimension, Source, Trend } from "./types";
import {
  calendarDays,
  dailyValues,
  intervalBands,
} from "@/utils/companion-trend";

const series: Record<Source, { color: string; dash?: string }> = {
  system_estimate: { color: "var(--xp-chart-system, #94b4ff)", dash: "5 4" },
  user_report: { color: "var(--xp-chart-user, #7ad6c8)" },
  user_correction: { color: "var(--xp-chart-correction, #f4b86e)", dash: "2 3" },
};
const fusionColor = "var(--xp-chart-fusion, #835bc2)";

export function TrendLegend({ fusion = false }: { fusion?: boolean }) {
  return (
    <div className="xj-legend">
      {(Object.keys(sources) as Source[]).map((source) => (
        <span key={source}>
          <svg width="23" height="12" viewBox="0 0 23 12" aria-hidden="true">
            {!fusion && (
              <line
                x1="0"
                x2="23"
                y1="6"
                y2="6"
                stroke={series[source].color}
                strokeDasharray={series[source].dash}
                strokeWidth="2"
              />
            )}
            <TrendPoint source={source} x={11.5} y={6} />
          </svg>
          {sources[source]}
        </span>
      ))}
      {fusion && (
        <span>
          <svg width="23" height="12" viewBox="0 0 23 12" aria-hidden="true">
            <line
              x1="0"
              x2="23"
              y1="6"
              y2="6"
              stroke={fusionColor}
              strokeWidth="2"
            />
            <circle cx="11.5" cy="6" r="2.5" fill={fusionColor} />
          </svg>
          融合估计
        </span>
      )}
    </div>
  );
}

function TrendPoint({
  source,
  x,
  y,
}: {
  source: Source;
  x: number;
  y: number;
}) {
  const fill = series[source].color;
  if (source === "user_report")
    return <circle cx={x} cy={y} r="4" fill={fill} />;
  return (
    <rect
      x={x - 3.5}
      y={y - 3.5}
      width="7"
      height="7"
      transform={
        source === "user_correction" ? `rotate(45 ${x} ${y})` : undefined
      }
      fill={fill}
    />
  );
}

export function TrendChart({
  trend,
  dimension,
  actions = [],
}: {
  trend: Trend;
  dimension: Dimension;
  actions?: ActionItem[];
}) {
  const [selectedDay, setSelectedDay] = useState("");
  const days = calendarDays(
    trend.previous_window.start,
    trend.settings.timezone,
  );
  const byDay = new Map<string, ActionItem[]>();
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: trend.settings.timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  for (const action of actions) {
    if (action.tracking?.dimension !== dimension) continue;
    const day = formatter.format(
      new Date(action.ended_at || action.tracking.started_at),
    );
    if (!days.includes(day)) continue;
    const group = byDay.get(day) || [];
    group.push(action);
    byDay.set(day, group);
  }
  const fused = trend.fusion?.dimensions[dimension];
  const v3 = trend.version === "daily_v3" && trend.method !== "kalman";
  return (
    <>
      <svg
        className="xj-chart"
        viewBox="0 0 660 190"
        role="img"
        aria-label={`${dimensions[dimension]}近14天趋势。${fused ? "紫色为融合估计，虚线为缺少直接记录的预测。" : "空白为没有记录。"}详细数值见下表。`}
      >
        {[0, 5, 10].map((value) => (
          <g key={value}>
            <line
              x1="38"
              x2="640"
              y1={145 - value * 12}
              y2={145 - value * 12}
              stroke="var(--xp-chart-grid, rgba(182, 166, 232, 0.16))"
            />
            <text x="10" y={149 - value * 12}>
              {value}
            </text>
          </g>
        ))}
        <line
          x1="338"
          x2="338"
          y1="15"
          y2="150"
          stroke="var(--xp-chart-midline, rgba(182, 166, 232, 0.34))"
          strokeDasharray="4 5"
        />
        <text x="150" y="182">
          前一周
        </text>
        <text x="465" y="182">
          本周
        </text>
        {(Object.keys(sources) as Source[]).map((source) => {
          const metric = trend.sources[source].dimensions[dimension];
          const raw = dailyValues(
            days,
            metric.previous_daily_means,
            metric.daily_means,
          );
          const smooth = v3
            ? dailyValues(days, {}, metric.daily_smoothed || {})
            : raw;
          const bands = v3
            ? intervalBands(days, metric.daily_intervals || {})
            : [];
          const alertIndex =
            v3 && metric.alert === "rising"
              ? days.indexOf(metric.alert_started_at || "")
              : -1;
          return (
            <g key={source}>
              {bands.map((run, index) =>
                run.length > 1 ? (
                  <polygon
                    key={index}
                    aria-label={`${sources[source]}80%重采样区间`}
                    points={[
                      ...run.map(
                        (p) => `${40 + p.index * 46},${145 - p.upper * 120}`,
                      ),
                      ...[...run]
                        .reverse()
                        .map(
                          (p) => `${40 + p.index * 46},${145 - p.lower * 120}`,
                        ),
                    ].join(" ")}
                    fill={series[source].color}
                    fillOpacity=".14"
                  >
                    <title>{sources[source]} 80%重采样区间</title>
                  </polygon>
                ) : (
                  <line
                    key={index}
                    x1={40 + run[0].index * 46}
                    x2={40 + run[0].index * 46}
                    y1={145 - run[0].upper * 120}
                    y2={145 - run[0].lower * 120}
                    stroke={series[source].color}
                    strokeWidth="4"
                    opacity=".3"
                  >
                    <title>{sources[source]} 单日位置的重采样区间</title>
                  </line>
                ),
              )}
              {!fused &&
                smooth.map((value, i) =>
                  value !== null && i > 0 && smooth[i - 1] !== null ? (
                    <line
                      key={days[i]}
                      x1={40 + (i - 1) * 46}
                      y1={145 - smooth[i - 1]! * 120}
                      x2={40 + i * 46}
                      y2={145 - value * 120}
                      stroke={series[source].color}
                      strokeDasharray={series[source].dash}
                      strokeWidth="2"
                    />
                  ) : null,
                )}
              {raw.map((value, i) =>
                value === null ? null : (
                  <g key={days[i]}>
                    <title>
                      {days[i]} {sources[source]}{" "}
                      {Number((value * 10).toFixed(2))}/10
                    </title>
                    <TrendPoint
                      source={source}
                      x={40 + i * 46}
                      y={145 - value * 120}
                    />
                  </g>
                ),
              )}
              {alertIndex >= 0 && (
                <g aria-label={`${sources[source]}连续上升信号`}>
                  <line
                    x1={40 + alertIndex * 46}
                    x2={40 + alertIndex * 46}
                    y1="17"
                    y2="150"
                    stroke={series[source].color}
                    strokeDasharray="3 4"
                  />
                  <text
                    x={35 + alertIndex * 46}
                    y="13"
                    fill={series[source].color}
                  >
                    ↑
                  </text>
                  <title>
                    {sources[source]} 连续上升信号起点 {metric.alert_started_at}
                  </title>
                </g>
              )}
            </g>
          );
        })}
        {fused &&
          days.map((day, i) => {
            const point = fused.daily[day];
            if (!point) return null;
            const prev = fused.daily[days[i - 1]];
            const x = 40 + i * 46;
            return (
              <g key={day} stroke={fusionColor}>
                <title>
                  {day} {point.observed ? "融合估计" : "预测"}{" "}
                  {(point.mean * 10).toFixed(1)}/10，80%模型区间{" "}
                  {point.interval80.map((v) => (v * 10).toFixed(1)).join("～")}
                </title>
                <line
                  x1={x}
                  x2={x}
                  y1={145 - point.interval80[1] * 120}
                  y2={145 - point.interval80[0] * 120}
                  strokeOpacity=".35"
                  strokeWidth="3"
                />
                {prev && (
                  <line
                    x1={x - 46}
                    x2={x}
                    y1={145 - prev.mean * 120}
                    y2={145 - point.mean * 120}
                    strokeWidth="2"
                    strokeDasharray={
                      prev.observed && point.observed ? undefined : "3 4"
                    }
                  />
                )}
                <circle
                  cx={x}
                  cy={145 - point.mean * 120}
                  r="2.5"
                  fill={point.observed ? fusionColor : "white"}
                />
              </g>
            );
          })}
      </svg>
      {byDay.size > 0 && (
        <>
          <div className="xj-action-dates" aria-label="按趋势日期查看小步骤">
            {days.map(
              (day, i) =>
                byDay.has(day) && (
                  <button
                    key={day}
                    style={{ left: `${((40 + i * 46) / 660) * 100}%` }}
                    aria-label={`${day} 的 ${byDay.get(day)!.length} 个小步骤`}
                    aria-expanded={selectedDay === day}
                    onClick={() =>
                      setSelectedDay(selectedDay === day ? "" : day)
                    }
                  >
                    {byDay.get(day)!.length}
                  </button>
                ),
            )}
          </div>
          <p className="xj-muted">点日期下方的数字，查看当天的小步骤。</p>
          {byDay.get(selectedDay)?.map((action) => (
            <div className="xj-checkin" key={action.id}>
              <strong>
                {selectedDay} ·{" "}
                {
                  { completed: "已完成", skipped: "已跳过", pending: "待尝试" }[
                    action.status
                  ]
                }
              </strong>
              <p>{action.text}</p>
              <p>{scorePair(action.tracking!)}</p>
            </div>
          ))}
        </>
      )}
    </>
  );
}

export function TrendSignals({
  trend,
  dimension,
}: {
  trend: Trend;
  dimension: Dimension;
}) {
  if (trend.version !== "daily_v3") return null;
  if (trend.method === "kalman") {
    const metric = trend.fusion?.dimensions[dimension];
    return (
      <div className="xj-trend-signals">
        <p className="xj-muted">
          紫线为融合估计，竖线为80%模型区间。空心点和虚线表示该维度当天缺少直接记录。
        </p>
        <p>
          本周有 {metric?.observed_days ?? 0}/7 天直接记录。
          {metric?.mean != null
            ? `${metric.age_days === 0 ? "今日融合估计" : "今日预测"}为 ${(metric.mean * 10).toFixed(1)}/10。`
            : "直接记录不足或已过期，暂不判断变化。"}
        </p>
        {metric?.alert_started_at && (
          <p role="status" className="xj-notice">
            自 {metric.alert_started_at} 起，{dimensions[dimension]}
            持续高于个人基线。
          </p>
        )}
      </div>
    );
  }
  const conflicts = trend.source_disagreement?.[dimension] || [];
  const selected = trend.preferred_sources?.[dimension];
  return (
    <div className="xj-trend-signals">
      <p className="xj-muted">
        标记为日记录，线为按日平滑值，半透明带为80%重采样区间。缺失日期留空，少于3个观测日时不绘制区间。
      </p>
      {conflicts.length > 0 && (
        <p className="xj-notice" role="status">
          本周有{conflicts.length}
          天的系统估计与你的记录相差超过3分（满分10分），本维度优先参考你的自报。
          {!trend.sources.user_report.dimensions[dimension]
            .eligible_for_decision &&
            "自报天数不足或记录已过期，暂不据此推断趋势。"}
        </p>
      )}
      {(Object.keys(sources) as Source[]).map((source) => {
        const metric = trend.sources[source].dimensions[dimension];
        return metric.alert === "rising" ? (
          <p key={source} className="xj-notice" role="status">
            {sources[source]}的{dimensions[dimension]}
            记录出现连续上升信号，起点为{metric.alert_started_at}。
            {selected !== source && "本次历史决策优先参考其他来源。"}
          </p>
        ) : null;
      })}
    </div>
  );
}
