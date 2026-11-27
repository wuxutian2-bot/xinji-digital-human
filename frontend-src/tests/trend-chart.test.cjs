const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
const React = require("react");
const { act, create } = require("react-test-renderer");
const cache = new Map();
function load(filename) {
  const absolute = path.resolve(__dirname, "../src/renderer/src", filename);
  if (cache.has(absolute)) return cache.get(absolute).exports;
  const module = { exports: {} };
  cache.set(absolute, module);
  const code = ts.transpileModule(fs.readFileSync(absolute, "utf8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
    },
  }).outputText;
  function localRequire(name) {
    if (name.startsWith("@/") || name.startsWith(".")) {
      const base = name.startsWith("@/")
        ? path.resolve(__dirname, "../src/renderer/src", name.slice(2))
        : path.resolve(path.dirname(absolute), name);
      return load([base + ".ts", base + ".tsx"].find(fs.existsSync));
    }
    return require(name);
  }
  new Function("require", "module", "exports", code)(
    localRequire,
    module,
    module.exports,
  );
  return module.exports;
}
const { TrendChart, TrendLegend, TrendSignals } = load(
  "components/companion/trend-chart.tsx",
);
function trend(version = "daily_v3") {
  const metric = {
    mean: 0.4,
    change: null,
    observed_days: 3,
    eligible_for_decision: true,
    previous_daily_means: {},
    daily_means: { "2026-11-02": 0.2, "2026-11-03": 0.3, "2026-11-05": 0.5 },
    daily_smoothed: {
      "2026-11-02": 0.2,
      "2026-11-03": 0.25,
      "2026-11-05": 0.4,
    },
    daily_intervals: {
      "2026-11-02": [0.1, 0.3],
      "2026-11-03": [0.15, 0.35],
      "2026-11-05": [0.3, 0.5],
    },
    alert: "rising",
    alert_started_at: "2026-11-03",
  };
  const empty = {
    ...metric,
    observed_days: 0,
    daily_means: {},
    daily_smoothed: {},
    daily_intervals: {},
    alert: null,
  };
  return {
    version,
    settings: { timezone: "Asia/Shanghai" },
    previous_window: { start: "2026-11-02T00:00:00+08:00" },
    sources: {
      system_estimate: { dimensions: { stress: metric } },
      user_report: { dimensions: { stress: { ...empty } } },
      user_correction: { dimensions: { stress: { ...empty } } },
    },
    preferred_sources: { stress: "system_estimate" },
    source_disagreement: { stress: [] },
  };
}
function render(component, value) {
  let view;
  act(() => {
    view = create(
      React.createElement(component, { trend: value, dimension: "stress" }),
    );
  });
  return view;
}
test("Kalman distinguishes direct evidence from forecasts and labels its model interval", () => {
  const value = trend();
  value.method = "kalman";
  value.fusion = {
    dimensions: {
      stress: {
        observed_days: 3,
        age_days: 1,
        mean: 0.4,
        alert_started_at: null,
        daily: {
          "2026-11-02": { mean: 0.42, interval80: [0.3, 0.5], observed: true },
          "2026-11-03": { mean: 0.4, interval80: [0.2, 0.6], observed: false },
        },
      },
    },
  };
  const chart = render(TrendChart, value);
  const contents = JSON.stringify(chart.toJSON());
  assert.match(contents, /80%模型区间/);
  assert.doesNotMatch(contents, /重采样/);
  assert.equal(
    chart.root.findAllByType("circle").filter((n) => n.props.fill === "white")
      .length,
    1,
  );
  const signals = render(TrendSignals, value);
  assert.match(JSON.stringify(signals.toJSON()), /今日预测为 4.0/);
  assert.doesNotMatch(JSON.stringify(signals.toJSON()), /优先参考/);
  act(() => {
    chart.unmount();
    signals.unmount();
  });
});
test("v3 draws an interval band without crossing a missing day and marks the alert", () => {
  const view = render(TrendChart, trend());
  assert.equal(view.root.findAllByType("rect").length, 3);
  const bands = view.root.findAllByType("polygon");
  assert.equal(bands.length, 1);
  assert.match(bands[0].props.points, /40,/);
  assert.doesNotMatch(bands[0].props.points, /178,/);
  assert.match(JSON.stringify(view.toJSON()), /连续上升信号起点/);
  act(() => view.unmount());
});
test("v2 uses its original daily points and does not show v3 alerts or intervals", () => {
  const value = trend("daily_v2");
  value.sources.user_report.dimensions.stress.daily_means = { "2026-11-02": 0 };
  value.sources.user_correction.dimensions.stress.daily_means = {
    "2026-11-03": 0.4,
  };
  const view = render(TrendChart, value);
  assert.equal(view.root.findAllByType("polygon").length, 0);
  const squares = view.root.findAllByType("rect");
  assert.equal(squares.filter((square) => !square.props.transform).length, 3);
  assert.equal(
    squares.filter((square) => square.props.transform?.startsWith("rotate(45 "))
      .length,
    1,
  );
  const points = view.root.findAllByType("circle");
  assert.equal(points.length, 1);
  assert.equal(points[0].props.cy, 145);
  assert.doesNotMatch(JSON.stringify(view.toJSON()), /连续上升信号起点/);
  act(() => view.unmount());
  const signal = render(TrendSignals, value);
  assert.equal(signal.toJSON(), null);
  act(() => signal.unmount());
});
test("source legend uses distinct line styles and matching marker shapes", () => {
  const view = render(TrendLegend);
  const lines = view.root.findAllByType("line");
  assert.equal(
    new Set(lines.map((line) => line.props.strokeDasharray)).size,
    3,
  );
  assert.equal(view.root.findAllByType("circle").length, 1);
  const squares = view.root.findAllByType("rect");
  assert.equal(squares.length, 2);
  assert.equal(squares.filter((square) => square.props.transform).length, 1);
  act(() => view.unmount());
});
test("source conflict explains self report precedence and insufficient self report days", () => {
  const value = trend();
  value.preferred_sources.stress = "user_report";
  value.source_disagreement.stress = ["2026-11-03"];
  value.sources.user_report.dimensions.stress.eligible_for_decision = false;
  const view = render(TrendSignals, value);
  const text = JSON.stringify(view.toJSON());
  assert.match(text, /本维度优先参考你的自报/);
  assert.match(text, /自报天数不足或记录已过期/);
  act(() => view.unmount());
});

const { recommendStep, evidenceText } = load(
  "components/companion/intervention-effects.ts",
);
const laterTurn = {
  timestamp: "2026-11-06T05:00:00Z",
  final_strategy: "collaborative_problem_solving",
  generation: "completed",
  intent: { advice_preference: "requested" },
  trace: {},
  state_estimate: {
    risk_level: "low",
    observed_dimensions: ["stress", "anxiety"],
    emotion: { stress: 0.8, anxiety: 0.4 },
  },
};
function attempt(after, overrides = {}) {
  return {
    status: "completed",
    text: "先写第一步",
    id: String(after),
    tracking: {
      method: "task_split",
      dimension: "stress",
      scene: "study",
      before: 8,
      after,
      started_at: "2026-11-03T16:00:00Z",
      reviewed_at: "2026-11-03T16:15:00Z",
      ...overrides,
    },
  };
}
test("recommends per dimension using matched pairs, including zero and skipped comparisons", () => {
  const actions = [
    attempt(5),
    attempt(0),
    attempt(6),
    { ...attempt(7), status: "skipped" },
    ...[2, 3, 3].map((n) =>
      attempt(n, { dimension: "anxiety", method: "breathing" }),
    ),
  ];
  const pick = (t) => recommendStep(actions, "要复习了", t);
  const result = pick(laterTurn);
  assert.equal(result.completed, 3);
  assert.equal(result.typical, 3);
  assert.equal(result.skippedChange, 1);
  assert.match(evidenceText(result), /跳过/);
  assert.equal(
    pick({
      ...laterTurn,
      state_estimate: {
        ...laterTurn.state_estimate,
        emotion: { stress: 0.3, anxiety: 0.8 },
      },
    }).plan.method,
    "breathing",
  );
  assert.equal(
    pick({ ...laterTurn, trace: { output_safety_override: true } }),
    undefined,
  );
  assert.equal(
    pick({ ...laterTurn, intent: { advice_preference: "declined" } }),
    undefined,
  );
  actions.push({ ...attempt(2), status: "skipped" });
  assert.equal(pick(laterTurn), undefined);
});
test("unpaired, expired, future, synthetic and unmatched attempts cannot manufacture evidence", () => {
  const actions = [
    attempt(3),
    attempt(4),
    attempt(null),
    attempt(1, { before: null }),
    attempt(1, { reviewed_at: "2026-11-03T17:15:00Z" }),
    attempt(1, { scene: "speaking" }),
    { ...attempt(1), synthetic: true },
    attempt(1, { before: 3 }),
    { status: "completed", feedback: "helpful" },
    attempt(1, {
      started_at: "2026-11-08T10:00:00Z",
      reviewed_at: "2026-11-08T10:10:00Z",
    }),
  ];
  assert.equal(recommendStep(actions, "复习", laterTurn), undefined);
});
test("trend date marker groups attempts by report timezone and opens scores", () => {
  const action = attempt(0);
  let view;
  act(() => {
    view = create(
      React.createElement(TrendChart, {
        trend: trend(),
        dimension: "stress",
        actions: [action],
      }),
    );
  });
  const marker = view.root.findByType("button");
  assert.match(marker.props["aria-label"], /2026-11-04/);
  act(() => marker.props.onClick());
  assert.match(JSON.stringify(view.toJSON()), /开始前 8 → 复评 0/);
  act(() => view.unmount());
});
