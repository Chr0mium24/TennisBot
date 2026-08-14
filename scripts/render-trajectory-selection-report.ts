#!/usr/bin/env bun
import { existsSync } from 'node:fs';
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { COURT_LENGTH, HALF_LENGTH, HALF_WIDTH } from '../packages/tennis-scene/src/court.ts';

interface PlainVector {
  x: number;
  y: number;
  z: number;
}

interface FrameRecord {
  frameId: number;
  time: number;
  truth: PlainVector;
  estimate: PlainVector | null;
  visibleBoth: boolean;
}

interface ServeRecord {
  index: number;
  truthLanding: PlainVector;
  frames: FrameRecord[];
}

interface ScenarioConfig {
  id: string;
  label: string;
  serveCount: number;
  fps: number;
  baselineM: number;
  rmsPx: number;
  noiseSeed: string;
}

interface Dataset {
  version: 1;
  generatedAt: string;
  cacheKey: string;
  config: ScenarioConfig;
  serves: ServeRecord[];
}

interface RunSummary {
  generatedAt: string;
  runDir: string;
  datasets: Array<{
    scenarioId: string;
    label: string;
    cacheKey: string;
    path: string;
    reused: boolean;
  }>;
  summaries: AlgorithmSummary[];
}

interface AlgorithmSummary {
  scenarioId: string;
  algorithmId: string;
  algorithmLabel: string;
  recognizedServes: number;
  recognitionRate: number;
  firstPredictionStats: Stats;
  finalErrorStats: Stats;
  medianErrorStats: Stats;
  p90ErrorStats: Stats;
  driftStats: Stats;
  maxStepDriftStats: Stats;
}

interface Stats {
  n: number;
  mean: number | null;
  median: number | null;
  p90: number | null;
  max: number | null;
}

interface PredictionPoint {
  time: number;
  depthM: number;
  landingErrorM: number;
}

interface LinePoint {
  x: number;
  y: number;
}

interface LineSeries {
  label: string;
  color: string;
  points: LinePoint[];
  dash?: string;
  marker?: 'circle' | 'square' | 'none';
}

interface ChartFile {
  filename: string;
  title: string;
  takeaway: string;
}

interface ChartDataExport {
  generatedAt: string;
  sourceRun: string;
  figures: ChartFile[];
  operatingEnvelope: {
    targetDepthErrorCm: number;
    rmsPx: number[];
    requiredBaselineCmByDepth: Record<string, LinePoint[]>;
  };
  decisionMatrix: MatrixData;
  depthErrorBaselineRmsCm: Record<string, MatrixData>;
  maxDistanceFor10cmByBaselineRmsM: MatrixData;
  theoreticalDepthByBaseline: Record<string, LinePoint[]>;
  theoreticalDepthByRms: Record<string, LinePoint[]>;
  formulaVsSimulationDepth: Record<string, Array<LinePoint & { kind: 'formula_median_abs_z' | 'simulation_median_abs_z' }>>;
  landingErrorByDepth: Record<string, Record<string, LinePoint[]>>;
  finalErrorMedianCm: Array<{ scenario: string; algorithm: string; valueCm: number | null }>;
  firstPredictionSeconds: Array<{ algorithm: string; valueS: number }>;
  weightedLsNearMidFarCm: Array<{ scenario: string; phase: string; valueCm: number | null }>;
}

interface MatrixData {
  rows: string[];
  cols: string[];
  values: Array<Array<number | null>>;
}

interface ReferenceDistance {
  key: string;
  valueM: number;
}

const ROOT = path.resolve('.');
const RUNS_DIR = path.join(ROOT, 'runs/trajectory_prediction/runs');
const FIGURE_DIR = path.join(ROOT, 'docs/trajectory_selection_figures_20260615');
const REPORT_PATH = path.join(ROOT, 'docs/trajectory_selection_report_20260615.md');
const CHART_DATA_PATH = path.join(FIGURE_DIR, 'chart_data.json');

const ROBOT_Z = -5.8;
const GRAVITY = 2.6;
const BALL_RADIUS = 0.18;
const IMAGE_WIDTH = 3840;
const IMAGE_HEIGHT = 2160;
const ASPECT = IMAGE_WIDTH / IMAGE_HEIGHT;
const WIDE_FOV_DEG = 96;
const TELE_FOV_DEG = 34;
const NORMAL_MEDIAN_ABS = 0.67448975;
const NORMAL_P90_ABS = 1.64485363;

const COLORS = {
  blue: '#2463eb',
  gold: '#b7791f',
  orange: '#d97706',
  olive: '#607a2f',
  pink: '#be4b7b',
  charcoal: '#1f2937',
  slate: '#64748b',
  grid: '#e5e7eb',
  axis: '#cbd5e1',
  passFill: '#d9e4ed',
  passStroke: '#4f6f88',
  warnFill: '#eee5cc',
  warnStroke: '#8a743d',
  failFill: '#ead8dd',
  failStroke: '#8f5f6b',
  paleBlue: '#dbeafe',
  paleGold: '#fef3c7',
  palePink: '#fce7f3',
} as const;

const SCENARIO_ORDER = [
  'short_baseline_noisy_30fps',
  'short_baseline_precise_30fps',
  'minimum_candidate_20cm_01px_30fps',
  'recommended_50cm_01px_30fps',
] as const;

const SCENARIO_LABELS: Record<string, string> = {
  short_baseline_noisy_30fps: '2.8cm / 1px',
  short_baseline_precise_30fps: '2.8cm / 0.001px',
  minimum_candidate_20cm_01px_30fps: '20cm / 0.1px',
  recommended_50cm_01px_30fps: '50cm / 0.1px',
  fps_compare_20cm_01px_60fps: '20cm / 0.1px / 60FPS',
};

const ALGORITHM_LABELS: Record<string, string> = {
  two_frame: 'Two-frame',
  weighted_ls_fixed_g_w9: 'Weighted LS9',
  ransac_ls_fixed_g_w12: 'RANSAC12',
};

const BASELINE_OPTIONS = [
  { label: '2.8cm', valueM: 0.028 },
  { label: '5cm', valueM: 0.05 },
  { label: '10cm', valueM: 0.1 },
  { label: '20cm', valueM: 0.2 },
  { label: '50cm', valueM: 0.5 },
] as const;

const RMS_OPTIONS = [
  { label: '0.001px', valuePx: 0.001 },
  { label: '0.01px', valuePx: 0.01 },
  { label: '0.1px', valuePx: 0.1 },
  { label: '1px', valuePx: 1 },
] as const;

const COURT_REFERENCE_DISTANCES: ReferenceDistance[] = [
  { key: '11.9', valueM: HALF_LENGTH },
  { key: '23.8', valueM: COURT_LENGTH },
];

const DEPTH_BINS = [
  { label: '2-4m', min: 2, max: 4, center: 3 },
  { label: '4-6m', min: 4, max: 6, center: 5 },
  { label: '6-8m', min: 6, max: 8, center: 7 },
  { label: '8-10m', min: 8, max: 10, center: 9 },
  { label: '10-12m', min: 10, max: 12, center: 11 },
  { label: '12-14m', min: 12, max: 14, center: 13 },
  { label: '14-16m', min: 14, max: 16, center: 15 },
  { label: '16-18m', min: 16, max: 18.5, center: 17 },
];

async function main(): Promise<void> {
  await mkdir(FIGURE_DIR, { recursive: true });
  const run = await loadLatestRunSummary();
  const datasets = await loadDatasets(run);
  const chartFiles: ChartFile[] = [];

  const operatingEnvelope = makeOperatingEnvelopeData(10, COURT_REFERENCE_DISTANCES);
  const depthErrorBaselineRmsCm = makeDepthErrorBaselineRmsCm(COURT_REFERENCE_DISTANCES);
  const maxDistanceFor10cmByBaselineRmsM = makeMaxDistanceForTargetDepthErrorM(10);
  const decisionMatrix = maxDistanceFor10cmByBaselineRmsM;
  const theoreticalDepthByBaseline = makeTheoreticalDepthByBaseline();
  const theoreticalDepthByRms = makeTheoreticalDepthByRms();
  const formulaVsSimulationDepth = makeFormulaVsSimulationDepth(datasets);
  const landingErrorByDepth = makeLandingErrorByDepth(datasets);
  const finalErrorMedianCm = makeFinalErrorMedian(run);
  const firstPredictionSeconds = makeFirstPredictionRows(run);
  const weightedLsNearMidFarCm = makeNearMidFarRows(landingErrorByDepth);

  chartFiles.push(await writeFigure(
    '00_selection_operating_envelope.svg',
    renderOperatingEnvelope({
      title: 'Baseline x RMS',
      subtitle: 'target error <=10; bands: <11.9, 11.9-23.8, >=23.8',
      targetDepthErrorCm: operatingEnvelope.targetDepthErrorCm,
      requiredBaselineCmByDepth: operatingEnvelope.requiredBaselineCmByDepth,
      candidatePoints: [
        { label: '2.8 / 1', baselineCm: 2.8, rmsPx: 1, status: 'fail' },
        { label: '2.8 / 0.001', baselineCm: 2.8, rmsPx: 0.001, status: 'pass' },
        { label: '20 / 0.1', baselineCm: 20, rmsPx: 0.1, status: 'warn' },
        { label: '50 / 0.1', baselineCm: 50, rmsPx: 0.1, status: 'pass' },
      ],
    }),
    '这张图用标准球场尺度替代任意 15m：半场 11.9m、全场 23.8m；曲线以上才满足对应距离的 <=10cm 深度误差目标。',
  ));

  chartFiles.push(await writeFigure(
    '00_selection_decision_matrix.svg',
    renderDecisionMatrix({
      title: 'Max usable distance',
      subtitle: 'target error <=10; colors split at 11.9 and 23.8',
      rows: decisionMatrix.rows,
      cols: decisionMatrix.cols,
      values: decisionMatrix.values,
    }),
    '决策矩阵直接给结论：2.8cm / 0.1px 只能到 8.3m，20cm / 0.1px 可到 22.2m，50cm / 0.1px 可到 35.2m。',
  ));

  chartFiles.push(await writeFigure(
    '08_weighted_ls_near_mid_far_heatmap.svg',
    renderHeatmap({
      title: 'Weighted LS9 在近/中/远场的落点误差',
      subtitle: '单元格为预测落点误差中位数，单位 cm；远场是主要风险来源',
      rows: SCENARIO_ORDER.map((id) => SCENARIO_LABELS[id]),
      cols: ['近场 <=5m', '中场 5-10m', '远场 >10m'],
      values: SCENARIO_ORDER.map((scenarioId) => ['near', 'mid', 'far'].map((phase) => weightedLsNearMidFarCm.find((row) => row.scenario === scenarioId && row.phase === phase)?.valueCm ?? null)),
    }),
    '近场通常明显收敛；选型时要按远场和中场能否稳定给 ROS/Gazebo 提前量来判断。',
  ));

  chartFiles.push(await writeFigure(
    '00a_baseline_rms_depth_error_half_court.svg',
    renderHeatmap({
      title: 'baseline × RMS 共同敏感性：11.9m 半场深度误差',
      subtitle: '公式计算，中位绝对 Z 误差，单位 cm；11.885m 是标准网球场半场长度',
      rows: depthErrorBaselineRmsCm['11.9'].rows,
      cols: depthErrorBaselineRmsCm['11.9'].cols,
      values: depthErrorBaselineRmsCm['11.9'].values,
      valueFormat: (value) => `${formatNumber(value, value < 1 ? 2 : 1)}cm`,
      colorMode: 'lowerIsBetter',
    }),
    '同一 baseline 下 RMS 每差 10 倍，深度误差也差 10 倍；半场距离下 20cm / 0.1px 已经比较稳。',
  ));

  chartFiles.push(await writeFigure(
    '00b_baseline_rms_depth_error_full_court.svg',
    renderHeatmap({
      title: 'baseline × RMS 共同敏感性：23.8m 全场深度误差',
      subtitle: '公式计算，中位绝对 Z 误差，单位 cm；23.77m 是标准网球场全长',
      rows: depthErrorBaselineRmsCm['23.8'].rows,
      cols: depthErrorBaselineRmsCm['23.8'].cols,
      values: depthErrorBaselineRmsCm['23.8'].values,
      valueFormat: (value) => `${formatNumber(value, value < 1 ? 2 : 1)}cm`,
      colorMode: 'lowerIsBetter',
    }),
    '按全场尺度看，20cm / 0.1px 接近但略低于 10cm 深度误差门槛，50cm / 0.1px 更稳。',
  ));

  chartFiles.push(await writeFigure(
    '00c_baseline_rms_max_10cm_distance.svg',
    renderHeatmap({
      title: 'baseline × RMS：保持 <=10cm 深度误差的最大距离',
      subtitle: '公式反解，单元格为中位绝对 Z 误差不超过 10cm 时的最大球距，单位 m',
      rows: maxDistanceFor10cmByBaselineRmsM.rows,
      cols: maxDistanceFor10cmByBaselineRmsM.cols,
      values: maxDistanceFor10cmByBaselineRmsM.values,
      valueFormat: (value) => `${formatNumber(value, 1)}m`,
      colorMode: 'higherIsBetter',
    }),
    '如果希望远场也有提前量，2.8cm / 0.1px 只能撑到约 8m；20cm / 0.1px 可到 22m，50cm / 0.1px 可到 35m。',
  ));

  chartFiles.push(await writeFigure(
    '01_theory_depth_error_by_baseline.svg',
    renderLineChart({
      title: '理论深度误差随距离和 baseline 变化',
      subtitle: 'RMS = 0.1px，虚拟 wide + tele 归一化视差公式；纵轴为中位绝对 Z 误差',
      xLabel: '球到机器人相机距离 Z (m)',
      yLabel: '理论中位绝对深度误差 (cm)',
      yScale: 'log',
      yTicks: [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100],
      yFormat: (value) => formatNumber(value, 2),
      series: Object.entries(theoreticalDepthByBaseline).map(([label, points], index) => ({
        label,
        color: [COLORS.pink, COLORS.orange, COLORS.gold, COLORS.blue, COLORS.olive][index] ?? COLORS.blue,
        points,
      })),
    }),
    'baseline 越大，Z^2 带来的远场深度误差越容易压住；20cm 是可测试下限，50cm 更稳。',
  ));

  chartFiles.push(await writeFigure(
    '02_theory_depth_error_by_rms_2p8cm.svg',
    renderLineChart({
      title: '2.8cm baseline 对 RMS 极端敏感',
      subtitle: '固定 baseline = 2.8cm；纵轴为理论中位绝对 Z 误差',
      xLabel: '球到机器人相机距离 Z (m)',
      yLabel: '理论中位绝对深度误差 (cm)',
      yScale: 'log',
      yTicks: [0.01, 0.05, 0.1, 0.5, 1, 5, 10, 50, 100, 500, 1000],
      yFormat: (value) => formatNumber(value, 2),
      series: Object.entries(theoreticalDepthByRms).map(([label, points], index) => ({
        label,
        color: [COLORS.olive, COLORS.blue, COLORS.gold, COLORS.orange, COLORS.pink][index] ?? COLORS.blue,
        points,
      })),
    }),
    '2.8cm 只有在 0.001px 级理想误差下才像样；1px 级输入误差会直接变成米级远场深度误差。',
  ));

  chartFiles.push(await writeFigure(
    '03_formula_vs_sim_depth_error.svg',
    renderLineChart({
      title: '公式计算与仿真深度误差对照',
      subtitle: '虚线=公式中位绝对 Z 误差；实线点=仿真分箱中位绝对 Z 误差',
      xLabel: '球到机器人相机距离 Z (m)',
      yLabel: '中位绝对 Z 误差 (cm)',
      yScale: 'log',
      yTicks: [0.01, 0.05, 0.1, 0.5, 1, 5, 10, 50, 100, 500],
      yFormat: (value) => formatNumber(value, 2),
      series: formulaVsSimulationSeries(formulaVsSimulationDepth),
    }),
    '仿真点和公式同阶，说明当前 wide + tele 归一化视差公式可以用于硬件初选。',
  ));

  chartFiles.push(await writeFigure(
    '04_landing_error_by_depth_20cm.svg',
    renderLineChart({
      title: '20cm / 0.1px / 30FPS 下算法对距离误差的影响',
      subtitle: '按每帧球距分箱；纵轴为该时刻预测落点的中位 XZ 误差',
      xLabel: '球到机器人相机距离 Z (m)',
      yLabel: '落点预测误差中位数 (cm)',
      yScale: 'log',
      yTicks: [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200],
      yFormat: (value) => formatNumber(value, 2),
      series: landingSeries(landingErrorByDepth.minimum_candidate_20cm_01px_30fps),
    }),
    '20cm 基线已经能让多帧算法进入厘米级；two-frame 在远场明显放大速度噪声。',
  ));

  chartFiles.push(await writeFigure(
    '05_landing_error_by_depth_2p8cm_precise.svg',
    renderLineChart({
      title: '2.8cm / 0.001px / 30FPS 理想短基线算法曲线',
      subtitle: '按每帧球距分箱；纵轴为该时刻预测落点的中位 XZ 误差',
      xLabel: '球到机器人相机距离 Z (m)',
      yLabel: '落点预测误差中位数 (cm)',
      yScale: 'log',
      yTicks: [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50],
      yFormat: (value) => formatNumber(value, 2),
      series: landingSeries(landingErrorByDepth.short_baseline_precise_30fps),
    }),
    '短基线在理想 RMS 下也必须靠多帧拟合；two-frame 仍会比 LS/RANSAC 抖一个数量级以上。',
  ));

  chartFiles.push(await writeFigure(
    '06_final_error_by_algorithm.svg',
    renderDotChart({
      title: '不同硬件场景下的最终落点误差',
      subtitle: '每组 120 次合法发球；横轴为各算法最终落点误差中位数',
      xLabel: '最终落点误差中位数 (cm)',
      xScale: 'log',
      xTicks: [0.03, 0.1, 0.3, 1, 3, 10, 30, 100, 300],
      rows: SCENARIO_ORDER.map((id) => SCENARIO_LABELS[id]),
      series: ['two_frame', 'weighted_ls_fixed_g_w9', 'ransac_ls_fixed_g_w12'].map((algorithmId, index) => ({
        label: ALGORITHM_LABELS[algorithmId],
        color: [COLORS.slate, COLORS.blue, COLORS.gold][index] ?? COLORS.blue,
        values: SCENARIO_ORDER.map((scenarioId) => finalErrorMedianCm.find((row) => row.scenario === scenarioId && row.algorithm === algorithmId)?.valueCm ?? null),
      })),
    }),
    '2.8cm / 1px 是硬件几何失败；20cm/50cm 配合多帧算法才是现实可选区间。',
  ));

  chartFiles.push(await writeFigure(
    '07_prediction_latency.svg',
    renderHorizontalBarChart({
      title: '预测轨迹首次输出延迟',
      subtitle: '30FPS 下按有效双目帧数估计；实验中位值与理论帧数一致',
      xLabel: '首次预测时间 (s)',
      rows: firstPredictionSeconds.map((row) => row.algorithm),
      values: firstPredictionSeconds.map((row) => row.valueS),
      color: COLORS.blue,
      xMax: 0.42,
      xTicks: [0, 0.1, 0.2, 0.3, 0.4],
      valueFormat: (value) => `${formatNumber(value, 3)}s`,
    }),
    'Weighted LS9 可在约 0.13s 出弱置信预测，RANSAC12 约 0.17s；等满窗口分别约 0.27s 和 0.37s。',
  ));

  const chartData: ChartDataExport = {
    generatedAt: new Date().toISOString(),
    sourceRun: run.runDir,
    figures: chartFiles,
    operatingEnvelope,
    decisionMatrix,
    depthErrorBaselineRmsCm,
    maxDistanceFor10cmByBaselineRmsM,
    theoreticalDepthByBaseline,
    theoreticalDepthByRms,
    formulaVsSimulationDepth,
    landingErrorByDepth,
    finalErrorMedianCm,
    firstPredictionSeconds,
    weightedLsNearMidFarCm,
  };

  await writeFile(CHART_DATA_PATH, `${JSON.stringify(chartData, null, 2)}\n`, 'utf8');
  await writeFile(REPORT_PATH, renderReport(run, chartFiles, chartData), 'utf8');

  console.log(`Wrote ${REPORT_PATH}`);
  console.log(`Wrote figures to ${FIGURE_DIR}`);
}

async function loadLatestRunSummary(): Promise<RunSummary> {
  const names = (await readdir(RUNS_DIR, { withFileTypes: true }))
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort();
  for (const name of names.reverse()) {
    const summaryPath = path.join(RUNS_DIR, name, 'summary.json');
    if (!existsSync(summaryPath)) continue;
    return JSON.parse(await readFile(summaryPath, 'utf8')) as RunSummary;
  }
  throw new Error(`No trajectory run summary found in ${RUNS_DIR}`);
}

async function loadDatasets(run: RunSummary): Promise<Record<string, Dataset>> {
  const datasets: Record<string, Dataset> = {};
  for (const item of run.datasets) {
    if (!SCENARIO_ORDER.includes(item.scenarioId as (typeof SCENARIO_ORDER)[number])) continue;
    datasets[item.scenarioId] = JSON.parse(await readFile(item.path, 'utf8')) as Dataset;
  }
  return datasets;
}

async function writeFigure(filename: string, svg: string, takeaway: string): Promise<ChartFile> {
  await writeFile(path.join(FIGURE_DIR, filename), svg, 'utf8');
  const title = titleFromSvg(svg);
  return { filename, title, takeaway };
}

function makeOperatingEnvelopeData(
  targetDepthErrorCm: number,
  distances: ReferenceDistance[],
): ChartDataExport['operatingEnvelope'] {
  const rmsPx = range(0, 120, 1).map((index) => 10 ** (-3 + (index / 120) * 3));
  return {
    targetDepthErrorCm,
    rmsPx,
    requiredBaselineCmByDepth: Object.fromEntries(distances.map((distance) => [
      distance.key,
      rmsPx.map((rms) => ({
        x: rms,
        y: requiredBaselineCmForMedianDepthError(distance.valueM, targetDepthErrorCm, rms),
      })),
    ])),
  };
}

function requiredBaselineCmForMedianDepthError(depthM: number, targetCm: number, rmsPx: number): number {
  const wideFx = getFx(WIDE_FOV_DEG);
  const teleFx = getFx(TELE_FOV_DEG);
  const sigmaQ = rmsPx * Math.sqrt(1 / (wideFx * wideFx) + 1 / (teleFx * teleFx));
  return ((NORMAL_MEDIAN_ABS * depthM * depthM * sigmaQ) / (targetCm / 100)) * 100;
}

function makeDepthErrorBaselineRmsCm(distances: ReferenceDistance[]): Record<string, MatrixData> {
  return Object.fromEntries(distances.map((distance) => [
    distance.key,
    {
      rows: BASELINE_OPTIONS.map((baseline) => baseline.label),
      cols: RMS_OPTIONS.map((rms) => rms.label),
      values: BASELINE_OPTIONS.map((baseline) => RMS_OPTIONS.map((rms) => (
        theoreticalMedianAbsDepthCm(distance.valueM, baseline.valueM, rms.valuePx)
      ))),
    },
  ]));
}

function makeMaxDistanceForTargetDepthErrorM(targetCm: number): MatrixData {
  return {
    rows: BASELINE_OPTIONS.map((baseline) => baseline.label),
    cols: RMS_OPTIONS.map((rms) => rms.label),
    values: BASELINE_OPTIONS.map((baseline) => RMS_OPTIONS.map((rms) => (
      maxDepthForMedianAbsErrorM(targetCm, baseline.valueM, rms.valuePx)
    ))),
  };
}

function maxDepthForMedianAbsErrorM(targetCm: number, baselineM: number, rmsPx: number): number {
  const wideFx = getFx(WIDE_FOV_DEG);
  const teleFx = getFx(TELE_FOV_DEG);
  const sigmaQ = rmsPx * Math.sqrt(1 / (wideFx * wideFx) + 1 / (teleFx * teleFx));
  return Math.sqrt((targetCm / 100) * baselineM / (NORMAL_MEDIAN_ABS * sigmaQ));
}

function makeTheoreticalDepthByBaseline(): Record<string, LinePoint[]> {
  return Object.fromEntries(BASELINE_OPTIONS.map(({ label, valueM }) => [
    label,
    range(2, 18, 0.5).map((depthM) => ({
      x: depthM,
      y: theoreticalMedianAbsDepthCm(depthM, valueM, 0.1),
    })),
  ]));
}

function makeTheoreticalDepthByRms(): Record<string, LinePoint[]> {
  return Object.fromEntries(RMS_OPTIONS.map(({ label, valuePx }) => [
    `${label} RMS`,
    range(2, 18, 0.5).map((depthM) => ({
      x: depthM,
      y: theoreticalMedianAbsDepthCm(depthM, 0.028, valuePx),
    })),
  ]));
}

function makeFormulaVsSimulationDepth(datasets: Record<string, Dataset>): ChartDataExport['formulaVsSimulationDepth'] {
  const selected = [
    'short_baseline_precise_30fps',
    'minimum_candidate_20cm_01px_30fps',
    'recommended_50cm_01px_30fps',
  ];
  const out: ChartDataExport['formulaVsSimulationDepth'] = {};
  for (const scenarioId of selected) {
    const dataset = datasets[scenarioId];
    if (!dataset) continue;
    const sim = binnedFrameValues(dataset, (frame) => frame.estimate ? Math.abs(frame.estimate.z - frame.truth.z) * 100 : null);
    const formula = DEPTH_BINS.map((bin) => ({
      x: bin.center,
      y: theoreticalMedianAbsDepthCm(bin.center, dataset.config.baselineM, dataset.config.rmsPx),
      kind: 'formula_median_abs_z' as const,
    }));
    out[scenarioId] = [
      ...formula,
      ...sim.map((point) => ({ ...point, kind: 'simulation_median_abs_z' as const })),
    ];
  }
  return out;
}

function makeLandingErrorByDepth(datasets: Record<string, Dataset>): ChartDataExport['landingErrorByDepth'] {
  const out: ChartDataExport['landingErrorByDepth'] = {};
  for (const scenarioId of SCENARIO_ORDER) {
    const dataset = datasets[scenarioId];
    if (!dataset) continue;
    out[scenarioId] = {};
    for (const algorithmId of ['two_frame', 'weighted_ls_fixed_g_w9', 'ransac_ls_fixed_g_w12']) {
      const predictions = dataset.serves.flatMap((serve) => runPredictions(serve, dataset.config, algorithmId));
      out[scenarioId][algorithmId] = binnedPredictionValues(predictions, (point) => point.landingErrorM * 100);
    }
  }
  return out;
}

function makeFinalErrorMedian(run: RunSummary): ChartDataExport['finalErrorMedianCm'] {
  const rows: ChartDataExport['finalErrorMedianCm'] = [];
  for (const scenario of SCENARIO_ORDER) {
    for (const algorithm of ['two_frame', 'weighted_ls_fixed_g_w9', 'ransac_ls_fixed_g_w12']) {
      const summary = run.summaries.find((item) => item.scenarioId === scenario && item.algorithmId === algorithm);
      rows.push({
        scenario,
        algorithm,
        valueCm: summary?.finalErrorStats.median === null || summary?.finalErrorStats.median === undefined
          ? null
          : summary.finalErrorStats.median * 100,
      });
    }
  }
  return rows;
}

function makeFirstPredictionRows(run: RunSummary): ChartDataExport['firstPredictionSeconds'] {
  const sourceScenario = 'minimum_candidate_20cm_01px_30fps';
  const rows = [
    { algorithm: 'Two-frame: 2帧', algorithmId: 'two_frame' },
    { algorithm: 'Weighted LS9: 5帧起算', algorithmId: 'weighted_ls_fixed_g_w9' },
    { algorithm: 'RANSAC12: 6帧起算', algorithmId: 'ransac_ls_fixed_g_w12' },
  ].map(({ algorithm, algorithmId }) => {
    const summary = run.summaries.find((item) => item.scenarioId === sourceScenario && item.algorithmId === algorithmId);
    return {
      algorithm,
      valueS: summary?.firstPredictionStats.median ?? 0,
    };
  });
  rows.push({ algorithm: 'Weighted LS9: 等满9帧', valueS: 8 / 30 });
  rows.push({ algorithm: 'RANSAC12: 等满12帧', valueS: 11 / 30 });
  return rows;
}

function makeNearMidFarRows(landingErrorByDepth: ChartDataExport['landingErrorByDepth']): ChartDataExport['weightedLsNearMidFarCm'] {
  const rows: ChartDataExport['weightedLsNearMidFarCm'] = [];
  for (const scenario of SCENARIO_ORDER) {
    const points = landingErrorByDepth[scenario]?.weighted_ls_fixed_g_w9 ?? [];
    rows.push({ scenario, phase: 'near', valueCm: median(points.filter((point) => point.x <= 5).map((point) => point.y)) });
    rows.push({ scenario, phase: 'mid', valueCm: median(points.filter((point) => point.x > 5 && point.x <= 10).map((point) => point.y)) });
    rows.push({ scenario, phase: 'far', valueCm: median(points.filter((point) => point.x > 10).map((point) => point.y)) });
  }
  return rows;
}

function formulaVsSimulationSeries(data: ChartDataExport['formulaVsSimulationDepth']): LineSeries[] {
  const colors = [COLORS.olive, COLORS.blue, COLORS.gold];
  const entries = Object.entries(data);
  const series: LineSeries[] = [];
  entries.forEach(([scenarioId, points], index) => {
    const color = colors[index] ?? COLORS.blue;
    const formula = points.filter((point) => point.kind === 'formula_median_abs_z');
    const sim = points.filter((point) => point.kind === 'simulation_median_abs_z');
    series.push({
      label: `${SCENARIO_LABELS[scenarioId]} 公式`,
      color,
      points: formula,
      dash: '6 5',
      marker: 'none',
    });
    series.push({
      label: `${SCENARIO_LABELS[scenarioId]} 仿真`,
      color,
      points: sim,
      marker: 'circle',
    });
  });
  return series;
}

function landingSeries(data: Record<string, LinePoint[]> | undefined): LineSeries[] {
  const rows = [
    { id: 'two_frame', color: COLORS.slate },
    { id: 'weighted_ls_fixed_g_w9', color: COLORS.blue },
    { id: 'ransac_ls_fixed_g_w12', color: COLORS.gold },
  ];
  return rows.map(({ id, color }) => ({
    label: ALGORITHM_LABELS[id],
    color,
    points: data?.[id] ?? [],
  }));
}

function runPredictions(serve: ServeRecord, scenario: ScenarioConfig, algorithmId: string): PredictionPoint[] {
  const predictions: PredictionPoint[] = [];
  const history: Array<{ time: number; point: PlainVector }> = [];
  let lastEstimate: PlainVector | null = null;
  let lastTime: number | null = null;

  for (const frame of serve.frames) {
    if (!frame.estimate) continue;
    const estimate = frame.estimate;
    const depthM = frame.truth.z - ROBOT_Z;
    if (algorithmId === 'two_frame') {
      if (lastEstimate && lastTime !== null) {
        const dt = Math.max(0.001, frame.time - lastTime);
        const velocity = divide(subtract(estimate, lastEstimate), dt);
        const landing = predictLandingFromState(estimate, velocity);
        predictions.push({
          time: frame.time,
          depthM,
          landingErrorM: distanceXZ(landing, serve.truthLanding),
        });
      }
      lastEstimate = estimate;
      lastTime = frame.time;
      continue;
    }

    history.push({ time: frame.time, point: estimate });
    let state: { position: PlainVector; velocity: PlainVector } | null = null;
    if (algorithmId === 'weighted_ls_fixed_g_w9') {
      const window = history.slice(-9);
      if (window.length >= 5) state = fitFixedGravity(window, true);
    }
    if (algorithmId === 'ransac_ls_fixed_g_w12') {
      const window = history.slice(-12);
      if (window.length >= 6) {
        const thresholdM = Math.max(0.08, theoreticalDepthSigmaM(11.7, scenario.baselineM, scenario.rmsPx) * 1.25);
        state = fitRansacFixedGravity(window, thresholdM, `${scenario.id}:${serve.index}:${frame.frameId}`);
      }
    }
    if (!state) continue;
    const landing = predictLandingFromState(state.position, state.velocity);
    predictions.push({
      time: frame.time,
      depthM,
      landingErrorM: distanceXZ(landing, serve.truthLanding),
    });
  }

  return predictions;
}

function fitFixedGravity(
  samples: Array<{ time: number; point: PlainVector }>,
  weighted: boolean,
): { position: PlainVector; velocity: PlainVector; residualM: number } | null {
  if (samples.length < 2) return null;
  const referenceTime = samples[samples.length - 1].time;
  const weights = samples.map((sample, index) => {
    if (!weighted) return 1;
    const age = referenceTime - sample.time;
    return Math.exp(-age / 0.18) * (0.6 + (index + 1) / samples.length);
  });
  const taus = samples.map((sample) => sample.time - referenceTime);
  const xFit = weightedLineFit(taus, samples.map((sample) => sample.point.x), weights);
  const zFit = weightedLineFit(taus, samples.map((sample) => sample.point.z), weights);
  const yValues = samples.map((sample, index) => sample.point.y + 0.5 * GRAVITY * taus[index] * taus[index]);
  const yFit = weightedLineFit(taus, yValues, weights);
  if (!xFit || !yFit || !zFit) return null;
  const position = { x: xFit.intercept, y: yFit.intercept, z: zFit.intercept };
  const velocity = { x: xFit.slope, y: yFit.slope, z: zFit.slope };
  const residualM = average(samples.map((sample) => trajectoryResidual(sample, referenceTime, position, velocity)));
  return { position, velocity, residualM };
}

function fitRansacFixedGravity(
  samples: Array<{ time: number; point: PlainVector }>,
  thresholdM: number,
  seed: string,
): { position: PlainVector; velocity: PlainVector; residualM: number } | null {
  const fallback = fitFixedGravity(samples, false);
  if (samples.length < 6) return fallback;

  let best: { position: PlainVector; velocity: PlainVector; residualM: number } | null = null;
  let bestInliers: Array<{ time: number; point: PlainVector }> = [];
  const iterations = Math.min(42, samples.length * 5);

  for (let i = 0; i < iterations; i += 1) {
    const subset = pickSubset(samples, 4, `${seed}:ransac:${i}`);
    const model = fitFixedGravity(subset, false);
    if (!model) continue;
    const referenceTime = subset[subset.length - 1].time;
    const inliers = samples.filter((sample) => trajectoryResidual(sample, referenceTime, model.position, model.velocity) <= thresholdM);
    const refined = inliers.length >= 4 ? fitFixedGravity(inliers, false) : null;
    if (!refined) continue;
    if (
      !best ||
      inliers.length > bestInliers.length ||
      (inliers.length === bestInliers.length && refined.residualM < best.residualM)
    ) {
      best = refined;
      bestInliers = inliers;
    }
  }

  if (!best) return fallback;
  if (bestInliers.length < Math.max(4, Math.ceil(samples.length * 0.5))) return fallback;
  return best;
}

function trajectoryResidual(
  sample: { time: number; point: PlainVector },
  referenceTime: number,
  position: PlainVector,
  velocity: PlainVector,
): number {
  const dt = sample.time - referenceTime;
  const predicted = {
    x: position.x + velocity.x * dt,
    y: position.y + velocity.y * dt - 0.5 * GRAVITY * dt * dt,
    z: position.z + velocity.z * dt,
  };
  return distance3(predicted, sample.point);
}

function weightedLineFit(xs: number[], ys: number[], weights: number[]): { intercept: number; slope: number } | null {
  let sw = 0;
  let sx = 0;
  let sy = 0;
  let sxx = 0;
  let sxy = 0;

  for (let i = 0; i < xs.length; i += 1) {
    const weight = weights[i];
    sw += weight;
    sx += weight * xs[i];
    sy += weight * ys[i];
    sxx += weight * xs[i] * xs[i];
    sxy += weight * xs[i] * ys[i];
  }

  const denom = sw * sxx - sx * sx;
  if (Math.abs(denom) < 1e-12) return null;
  const slope = (sw * sxy - sx * sy) / denom;
  return { intercept: (sy - slope * sx) / sw, slope };
}

function predictLandingFromState(position: PlainVector, velocity: PlainVector): PlainVector {
  const time = solveGroundTime(position.y, velocity.y, BALL_RADIUS);
  return {
    x: clamp(position.x + velocity.x * time, -HALF_WIDTH, HALF_WIDTH),
    y: BALL_RADIUS,
    z: clamp(position.z + velocity.z * time, -HALF_LENGTH, HALF_LENGTH),
  };
}

function solveGroundTime(y: number, vy: number, groundY: number): number {
  const a = -0.5 * GRAVITY;
  const b = vy;
  const c = y - groundY;
  const discriminant = Math.max(0, b * b - 4 * a * c);
  const rootA = (-b - Math.sqrt(discriminant)) / (2 * a);
  const rootB = (-b + Math.sqrt(discriminant)) / (2 * a);
  return Math.max(rootA, rootB, 0.01);
}

function binnedFrameValues(dataset: Dataset, pick: (frame: FrameRecord) => number | null): LinePoint[] {
  return DEPTH_BINS.map((bin) => {
    const values = dataset.serves.flatMap((serve) => serve.frames
      .filter((frame) => {
        const depthM = frame.truth.z - ROBOT_Z;
        return depthM >= bin.min && depthM < bin.max;
      })
      .map(pick)
      .filter((value): value is number => value !== null && Number.isFinite(value)));
    return { x: bin.center, y: median(values) ?? Number.NaN };
  }).filter((point) => Number.isFinite(point.y));
}

function binnedPredictionValues(points: PredictionPoint[], pick: (point: PredictionPoint) => number): LinePoint[] {
  return DEPTH_BINS.map((bin) => {
    const values = points
      .filter((point) => point.depthM >= bin.min && point.depthM < bin.max)
      .map(pick)
      .filter(Number.isFinite);
    return { x: bin.center, y: median(values) ?? Number.NaN };
  }).filter((point) => Number.isFinite(point.y));
}

function theoreticalMedianAbsDepthCm(depthM: number, baselineM: number, rmsPx: number): number {
  return theoreticalDepthSigmaM(depthM, baselineM, rmsPx) * NORMAL_MEDIAN_ABS * 100;
}

function theoreticalDepthSigmaM(depthM: number, baselineM: number, rmsPx: number): number {
  const wideFx = getFx(WIDE_FOV_DEG);
  const teleFx = getFx(TELE_FOV_DEG);
  const sigmaQ = rmsPx * Math.sqrt(1 / (wideFx * wideFx) + 1 / (teleFx * teleFx));
  return (depthM * depthM * sigmaQ) / baselineM;
}

function getFx(fovDeg: number): number {
  const horizontalFov = (fovDeg * Math.PI) / 180;
  return IMAGE_WIDTH / (2 * Math.tan(horizontalFov / 2));
}

function getFy(fovDeg: number): number {
  const horizontalFov = (fovDeg * Math.PI) / 180;
  const verticalFov = 2 * Math.atan(Math.tan(horizontalFov / 2) / ASPECT);
  return IMAGE_HEIGHT / (2 * Math.tan(verticalFov / 2));
}

function renderReport(run: RunSummary, figures: ChartFile[], data: ChartDataExport): string {
  const fxWide = getFx(WIDE_FOV_DEG);
  const fxTele = getFx(TELE_FOV_DEG);
  const fyWide = getFy(WIDE_FOV_DEG);
  const fyTele = getFy(TELE_FOV_DEG);
  const recommendations = [
    ['真实接球推荐', '50cm baseline + <=0.1px 综合 RMS + Weighted LS9 主算法 + RANSAC 离群点保护'],
    ['最低可继续验证', '20cm baseline + <=0.1px 综合 RMS；半场稳，全场 23.77m 门槛略差一点'],
    ['不推荐', '2.8cm baseline + 1px RMS；远场和近场都会被几何误差拖垮'],
    ['只适合理想验证', '2.8cm baseline + 0.001px RMS；仿真很好，但真实 YOLO/标定很难达到'],
  ];

  return `# 轨迹预测选型图表报告 - 2026-06-15

## 结论

这组图的目标是确认 baseline、检测/标定 RMS、球距离和算法如何共同影响落点精度。
结果很清楚：误差首先由双目几何决定，远场按 \`Z^2 / B\` 放大；算法负责把多帧噪声压
下来，但不能把糟糕的硬件几何变成可用硬件。

选型时优先看工程决策图，而不是先看普通热力图：\`baseline × RMS\` 的可用域图能直接
暴露“短 baseline 必须极低 RMS”这个耦合关系；\`近/中/远场\` 矩阵能暴露预测误差主要
集中在远场。

标准网球场全长是 \`${formatNumber(COURT_LENGTH, 2)}m\`，半场长度是
\`${formatNumber(HALF_LENGTH, 3)}m\`。本报告核心图用 \`11.9\` 和 \`23.8\` 作为半场/全场
两个选型边界，不再使用任意的 15m 阈值。

| 选型 | 建议 |
| --- | --- |
${recommendations.map(([name, value]) => `| ${name} | ${value} |`).join('\n')}

## 先看这四张

1. \`00_selection_operating_envelope.svg\`：最重要，直接看 baseline/RMS 组合是否进入真实球场可用域。
2. \`00_selection_decision_matrix.svg\`：最适合做硬件取舍，只显示颜色和最大可用距离数字。
3. \`08_weighted_ls_near_mid_far_heatmap.svg\`：仿真里 Weighted LS9 的近/中/远场落点误差。
4. \`00b_baseline_rms_depth_error_full_court.svg\`：标准全场 23.77m 下同一组合会被 \`Z^2\` 继续放大。

## 公式

当前采用更贴近 wide + tele 的归一化视差误差：

\`\`\`text
sigma_q = sigma_px * sqrt(1 / f_wide^2 + 1 / f_tele^2)
sigma_Z = Z^2 / B * sigma_q
median_abs_Z ~= 0.67449 * sigma_Z
p90_abs_Z ~= 1.64485 * sigma_Z
\`\`\`

本报告使用的相机参数：

| 参数 | 值 |
| --- | ---: |
| wide 水平 FOV | ${WIDE_FOV_DEG} deg |
| tele 水平 FOV | ${TELE_FOV_DEG} deg |
| 图像尺寸 | ${IMAGE_WIDTH} x ${IMAGE_HEIGHT} |
| wide fx / fy | ${formatNumber(fxWide, 1)} / ${formatNumber(fyWide, 1)} px |
| tele fx / fy | ${formatNumber(fxTele, 1)} / ${formatNumber(fyTele, 1)} px |

## 图表

${figures.map((figure) => `### ${figure.title}

![${figure.title}](trajectory_selection_figures_20260615/${figure.filename})

${figure.takeaway}
`).join('\n')}

## 关键数值

### 公式计算：半场 11.885m 下的中位绝对深度误差

| baseline | ${RMS_OPTIONS.map((rms) => rms.label).join(' | ')} |
| --- | ---: | ---: | ---: | ---: |
${BASELINE_OPTIONS.map((baseline) => `| ${baseline.label} | ${RMS_OPTIONS.map((rms) => `${formatNumber(theoreticalMedianAbsDepthCm(HALF_LENGTH, baseline.valueM, rms.valuePx), 2)}cm`).join(' | ')} |`).join('\n')}

### 公式计算：全场 23.77m 下的中位绝对深度误差

| baseline | ${RMS_OPTIONS.map((rms) => rms.label).join(' | ')} |
| --- | ---: | ---: | ---: | ---: |
${BASELINE_OPTIONS.map((baseline) => `| ${baseline.label} | ${RMS_OPTIONS.map((rms) => `${formatNumber(theoreticalMedianAbsDepthCm(COURT_LENGTH, baseline.valueM, rms.valuePx), 2)}cm`).join(' | ')} |`).join('\n')}

### 公式反解：保持 <=10cm 中位绝对深度误差的最大距离

| baseline | ${data.maxDistanceFor10cmByBaselineRmsM.cols.join(' | ')} |
| --- | ---: | ---: | ---: | ---: |
${data.maxDistanceFor10cmByBaselineRmsM.rows.map((row, rowIndex) => `| ${row} | ${data.maxDistanceFor10cmByBaselineRmsM.values[rowIndex].map((value) => value === null ? 'n/a' : `${formatNumber(value, 1)}m`).join(' | ')} |`).join('\n')}

### Weighted LS9 近/中/远场落点误差中位数

| 场景 | 近场 <=5m | 中场 5-10m | 远场 >10m |
| --- | ---: | ---: | ---: |
${SCENARIO_ORDER.map((scenario) => {
  const near = data.weightedLsNearMidFarCm.find((row) => row.scenario === scenario && row.phase === 'near')?.valueCm;
  const mid = data.weightedLsNearMidFarCm.find((row) => row.scenario === scenario && row.phase === 'mid')?.valueCm;
  const far = data.weightedLsNearMidFarCm.find((row) => row.scenario === scenario && row.phase === 'far')?.valueCm;
  return `| ${SCENARIO_LABELS[scenario]} | ${formatNullableCm(near)} | ${formatNullableCm(mid)} | ${formatNullableCm(far)} |`;
}).join('\n')}

### 最终落点误差中位数

| 场景 | Two-frame | Weighted LS9 | RANSAC12 |
| --- | ---: | ---: | ---: |
${SCENARIO_ORDER.map((scenario) => {
  const two = data.finalErrorMedianCm.find((row) => row.scenario === scenario && row.algorithm === 'two_frame')?.valueCm;
  const wls = data.finalErrorMedianCm.find((row) => row.scenario === scenario && row.algorithm === 'weighted_ls_fixed_g_w9')?.valueCm;
  const ransac = data.finalErrorMedianCm.find((row) => row.scenario === scenario && row.algorithm === 'ransac_ls_fixed_g_w12')?.valueCm;
  return `| ${SCENARIO_LABELS[scenario]} | ${formatNullableCm(two)} | ${formatNullableCm(wls)} | ${formatNullableCm(ransac)} |`;
}).join('\n')}

## 判断方式

- 如果目标是先在仿真里验证前端预测轨迹，\`Weighted LS9\` 是首选：30FPS 下约 \`0.13s\` 出第一条预测，等满 9 帧约 \`0.27s\` 更稳。
- 如果 YOLO 或双目三角测量会偶尔跳点，用 \`RANSAC12\` 做离群点保护：30FPS 下约 \`0.17s\` 出第一条预测，等满 12 帧约 \`0.37s\`。
- 如果要选真实硬件，优先看远场和中场误差，不要只看近场。近场通常会收敛，远场才决定机器人是否有足够提前量。
- 当前仿真没有空气阻力、旋转、真实 YOLO 漏检/误检、双目时间同步误差和真实标定板残差；这些会让真实结果比本报告更差。

## 数据来源

- 轨迹算法汇总：\`${run.runDir}/summary.json\`
- 可复用仿真数据集：\`runs/trajectory_prediction/datasets/*.json\`
- 图表数据导出：\`${path.relative(ROOT, CHART_DATA_PATH)}\`
`;
}

function renderOperatingEnvelope(options: {
  title: string;
  subtitle: string;
  targetDepthErrorCm: number;
  requiredBaselineCmByDepth: Record<string, LinePoint[]>;
  candidatePoints: Array<{ label: string; baselineCm: number; rmsPx: number; status: 'pass' | 'warn' | 'fail' }>;
}): string {
  const width = 1080;
  const height = 680;
  const margin = { top: 118, right: 280, bottom: 88, left: 104 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const xMin = 0.001;
  const xMax = 1;
  const yMin = 2;
  const yMax = 80;
  const scaleX = (value: number) => margin.left + ((Math.log10(value) - Math.log10(xMin)) / (Math.log10(xMax) - Math.log10(xMin))) * plotWidth;
  const scaleY = (value: number) => margin.top + plotHeight - ((Math.log10(value) - Math.log10(yMin)) / (Math.log10(yMax) - Math.log10(yMin))) * plotHeight;
  const clampBaseline = (value: number) => clamp(value, yMin, yMax);
  const distanceKeys = Object.keys(options.requiredBaselineCmByDepth).sort((a, b) => Number.parseFloat(a) - Number.parseFloat(b));
  const halfKey = distanceKeys[0];
  const fullKey = distanceKeys[1];
  const halfDistanceM = Number.parseFloat(halfKey);
  const fullDistanceM = Number.parseFloat(fullKey);
  const curveHalf = options.requiredBaselineCmByDepth[halfKey];
  const curveFull = options.requiredBaselineCmByDepth[fullKey];
  const curvePath = (points: LinePoint[]) => points
    .map((point, index) => `${index === 0 ? 'M' : 'L'} ${scaleX(point.x).toFixed(2)} ${scaleY(clampBaseline(point.y)).toFixed(2)}`)
    .join(' ');
  const areaAbove = (points: LinePoint[]) => [
    `M ${margin.left} ${margin.top}`,
    `L ${margin.left + plotWidth} ${margin.top}`,
    ...points.slice().reverse().map((point) => `L ${scaleX(point.x).toFixed(2)} ${scaleY(clampBaseline(point.y)).toFixed(2)}`),
    'Z',
  ].join(' ');
  const areaBetween = (upper: LinePoint[], lower: LinePoint[]) => [
    `M ${scaleX(upper[0].x).toFixed(2)} ${scaleY(clampBaseline(upper[0].y)).toFixed(2)}`,
    ...upper.slice(1).map((point) => `L ${scaleX(point.x).toFixed(2)} ${scaleY(clampBaseline(point.y)).toFixed(2)}`),
    ...lower.slice().reverse().map((point) => `L ${scaleX(point.x).toFixed(2)} ${scaleY(clampBaseline(point.y)).toFixed(2)}`),
    'Z',
  ].join(' ');
  const areaBelow = (points: LinePoint[]) => [
    `M ${scaleX(points[0].x).toFixed(2)} ${scaleY(clampBaseline(points[0].y)).toFixed(2)}`,
    ...points.slice(1).map((point) => `L ${scaleX(point.x).toFixed(2)} ${scaleY(clampBaseline(point.y)).toFixed(2)}`),
    `L ${margin.left + plotWidth} ${margin.top + plotHeight}`,
    `L ${margin.left} ${margin.top + plotHeight}`,
    'Z',
  ].join(' ');
  const statusColor = (status: 'pass' | 'warn' | 'fail') => {
    if (status === 'pass') return COLORS.passStroke;
    if (status === 'warn') return COLORS.warnStroke;
    return COLORS.failStroke;
  };
  const xTicks = [0.001, 0.01, 0.1, 1];
  const yTicks = [2.8, 5, 10, 20, 50, 80];
  const parts = [svgHeader(width, height), chartTitle(options.title, options.subtitle)];

  parts.push(`<rect x="${margin.left}" y="${margin.top}" width="${plotWidth}" height="${plotHeight}" fill="#ffffff" stroke="${COLORS.axis}"/>`);
  parts.push(`<path d="${areaBelow(curveHalf)}" fill="${COLORS.failFill}" opacity="0.72"/>`);
  parts.push(`<path d="${areaBetween(curveFull, curveHalf)}" fill="${COLORS.warnFill}" opacity="0.8"/>`);
  parts.push(`<path d="${areaAbove(curveFull)}" fill="${COLORS.passFill}" opacity="0.8"/>`);

  for (const tick of xTicks) {
    const x = scaleX(tick);
    parts.push(`<line x1="${x}" y1="${margin.top}" x2="${x}" y2="${margin.top + plotHeight}" stroke="${COLORS.grid}" stroke-width="1"/>`);
    parts.push(`<text x="${x}" y="${margin.top + plotHeight + 30}" text-anchor="middle" class="tick">${formatRmsTick(tick)}</text>`);
  }
  for (const tick of yTicks) {
    const y = scaleY(tick);
    parts.push(`<line x1="${margin.left}" y1="${y}" x2="${margin.left + plotWidth}" y2="${y}" stroke="${COLORS.grid}" stroke-width="1"/>`);
    parts.push(`<text x="${margin.left - 12}" y="${y + 4}" text-anchor="end" class="tick">${formatNumber(tick, tick < 10 ? 1 : 0)}</text>`);
  }

  parts.push(`<path d="${curvePath(curveHalf)}" fill="none" stroke="${COLORS.slate}" stroke-width="2.4" stroke-dasharray="6 5"/>`);
  parts.push(`<path d="${curvePath(curveFull)}" fill="none" stroke="${COLORS.charcoal}" stroke-width="3"/>`);
  parts.push(`<text x="${scaleX(0.032)}" y="${scaleY(requiredBaselineCmForMedianDepthError(halfDistanceM, options.targetDepthErrorCm, 0.032)) - 12}" class="callout">${halfKey}</text>`);
  parts.push(`<text x="${scaleX(0.032)}" y="${scaleY(requiredBaselineCmForMedianDepthError(fullDistanceM, options.targetDepthErrorCm, 0.032)) - 12}" class="callout strong">${fullKey}</text>`);

  for (const point of options.candidatePoints) {
    const x = scaleX(point.rmsPx);
    const y = scaleY(point.baselineCm);
    const color = statusColor(point.status);
    const dx = point.rmsPx > 0.7 ? -112 : 10;
    const dy = point.baselineCm < 4 ? -10 : -12;
    parts.push(`<circle cx="${x}" cy="${y}" r="6.5" fill="#ffffff" stroke="${color}" stroke-width="3"/>`);
    parts.push(`<text x="${x + dx}" y="${y + dy}" class="pointLabel">${escapeXml(point.label)}</text>`);
  }

  parts.push(`<text x="${margin.left + plotWidth / 2}" y="${height - 28}" text-anchor="middle" class="axis">RMS</text>`);
  parts.push(`<text x="30" y="${margin.top + plotHeight / 2}" text-anchor="middle" transform="rotate(-90 30 ${margin.top + plotHeight / 2})" class="axis">baseline</text>`);

  const legendX = margin.left + plotWidth + 28;
  const legendY = margin.top + 4;
  const legendRows = [
    { label: `>=${fullKey}`, fill: COLORS.passFill, stroke: COLORS.passStroke },
    { label: `${halfKey}-${fullKey}`, fill: COLORS.warnFill, stroke: COLORS.warnStroke },
    { label: `<${halfKey}`, fill: COLORS.failFill, stroke: COLORS.failStroke },
  ];
  legendRows.forEach((row, index) => {
    const y = legendY + index * 32;
    parts.push(`<rect x="${legendX}" y="${y}" width="22" height="16" fill="${row.fill}" stroke="${row.stroke}" stroke-width="1.5"/>`);
    parts.push(`<text x="${legendX + 32}" y="${y + 12}" class="legend">${escapeXml(row.label)}</text>`);
  });
  parts.push(`<line x1="${legendX}" y1="${legendY + 114}" x2="${legendX + 28}" y2="${legendY + 114}" stroke="${COLORS.charcoal}" stroke-width="3"/>`);
  parts.push(`<text x="${legendX + 38}" y="${legendY + 119}" class="legend">${fullKey}</text>`);
  parts.push(`<line x1="${legendX}" y1="${legendY + 145}" x2="${legendX + 28}" y2="${legendY + 145}" stroke="${COLORS.slate}" stroke-width="2.4" stroke-dasharray="6 5"/>`);
  parts.push(`<text x="${legendX + 38}" y="${legendY + 150}" class="legend">${halfKey}</text>`);

  parts.push(svgFooter());
  return parts.join('\n');
}

function renderDecisionMatrix(options: {
  title: string;
  subtitle: string;
  rows: string[];
  cols: string[];
  values: Array<Array<number | null>>;
}): string {
  const width = 1040;
  const height = 650;
  const margin = { top: 158, right: 74, bottom: 92, left: 168 };
  const cellW = 178;
  const cellH = 70;
  const statusFor = (value: number | null) => {
    if (value === null || !Number.isFinite(value)) return { fill: '#f8fafc' };
    if (value >= COURT_LENGTH) return { fill: COLORS.passFill };
    if (value >= HALF_LENGTH) return { fill: COLORS.warnFill };
    return { fill: COLORS.failFill };
  };
  const parts = [svgHeader(width, height), chartTitle(options.title, options.subtitle)];
  const legendRows = [
    { label: `>=${formatNumber(COURT_LENGTH, 1)}`, fill: COLORS.passFill, stroke: COLORS.passStroke },
    { label: `${formatNumber(HALF_LENGTH, 1)}-${formatNumber(COURT_LENGTH, 1)}`, fill: COLORS.warnFill, stroke: COLORS.warnStroke },
    { label: `<${formatNumber(HALF_LENGTH, 1)}`, fill: COLORS.failFill, stroke: COLORS.failStroke },
  ];
  parts.push(`<text x="${margin.left}" y="92" class="axis">max usable distance (m)</text>`);
  legendRows.forEach((row, index) => {
    const x = margin.left + 185 + index * 128;
    parts.push(`<rect x="${x}" y="80" width="22" height="14" fill="${row.fill}"/>`);
    parts.push(`<text x="${x + 30}" y="92" class="legend">${escapeXml(row.label)}</text>`);
  });
  const tableWidth = options.cols.length * cellW;
  const tableHeight = options.rows.length * cellH;
  options.cols.forEach((col, colIndex) => {
    const x = margin.left + colIndex * cellW + cellW / 2;
    parts.push(`<text x="${x}" y="${margin.top - 22}" text-anchor="middle" class="rowlabel">${escapeXml(stripUnitLabel(col))}</text>`);
  });
  parts.push(`<text x="${margin.left + tableWidth / 2}" y="${margin.top - 52}" text-anchor="middle" class="axis">RMS error (px)</text>`);
  parts.push(`<text x="${margin.left - 72}" y="${margin.top - 22}" text-anchor="middle" class="axis">baseline (cm)</text>`);
  options.rows.forEach((row, rowIndex) => {
    const y = margin.top + rowIndex * cellH;
    parts.push(`<text x="${margin.left - 18}" y="${y + cellH / 2 + 5}" text-anchor="end" class="rowlabel">${escapeXml(stripUnitLabel(row))}</text>`);
    options.cols.forEach((_col, colIndex) => {
      const x = margin.left + colIndex * cellW;
      const value = options.values[rowIndex][colIndex];
      const status = statusFor(value);
      parts.push(`<rect x="${x}" y="${y}" width="${cellW - 6}" height="${cellH - 6}" fill="${status.fill}"/>`);
      parts.push(`<text x="${x + cellW / 2 - 3}" y="${y + 41}" text-anchor="middle" class="matrixValue">${value === null ? 'n/a' : formatNumber(value, 1)}</text>`);
    });
  });
  parts.push(`<text x="${margin.left + tableWidth / 2}" y="${height - 34}" text-anchor="middle" class="note">${escapeXml('Cell value: maximum ball distance satisfying median absolute depth error <= 10 cm.')}</text>`);
  parts.push(svgFooter());
  return parts.join('\n');
}

function renderLineChart(options: {
  title: string;
  subtitle: string;
  xLabel: string;
  yLabel: string;
  series: LineSeries[];
  yScale?: 'linear' | 'log';
  yTicks?: number[];
  yFormat?: (value: number) => string;
}): string {
  const width = 980;
  const height = 600;
  const margin = { top: 92, right: 215, bottom: 78, left: 92 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const allPoints = options.series.flatMap((series) => series.points).filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y) && point.y > 0);
  const xMin = Math.min(...allPoints.map((point) => point.x));
  const xMax = Math.max(...allPoints.map((point) => point.x));
  const yTickValues = options.yTicks ?? niceTicks(Math.min(...allPoints.map((point) => point.y)), Math.max(...allPoints.map((point) => point.y)), 6);
  const yMin = Math.min(...yTickValues.filter((value) => value > 0));
  const yMax = Math.max(...yTickValues);
  const yLog = options.yScale === 'log';
  const scaleX = (value: number) => margin.left + ((value - xMin) / (xMax - xMin)) * plotWidth;
  const scaleY = (value: number) => {
    const t = yLog
      ? (Math.log(value) - Math.log(yMin)) / (Math.log(yMax) - Math.log(yMin))
      : (value - yMin) / (yMax - yMin);
    return margin.top + plotHeight - t * plotHeight;
  };
  const xTicks = niceTicks(xMin, xMax, 8);

  const parts = [svgHeader(width, height), chartTitle(options.title, options.subtitle)];
  parts.push(`<rect x="${margin.left}" y="${margin.top}" width="${plotWidth}" height="${plotHeight}" fill="#ffffff" stroke="${COLORS.grid}"/>`);

  for (const tick of yTickValues) {
    if (tick <= 0) continue;
    const y = scaleY(tick);
    parts.push(`<line x1="${margin.left}" y1="${y}" x2="${margin.left + plotWidth}" y2="${y}" stroke="${COLORS.grid}" stroke-width="1"/>`);
    parts.push(`<text x="${margin.left - 12}" y="${y + 4}" text-anchor="end" class="tick">${escapeXml((options.yFormat ?? formatNumber)(tick))}</text>`);
  }

  for (const tick of xTicks) {
    const x = scaleX(tick);
    parts.push(`<line x1="${x}" y1="${margin.top}" x2="${x}" y2="${margin.top + plotHeight}" stroke="${COLORS.grid}" stroke-width="1" opacity="0.45"/>`);
    parts.push(`<text x="${x}" y="${margin.top + plotHeight + 28}" text-anchor="middle" class="tick">${formatNumber(tick, 0)}</text>`);
  }

  parts.push(`<text x="${margin.left + plotWidth / 2}" y="${height - 24}" text-anchor="middle" class="axis">${escapeXml(options.xLabel)}</text>`);
  parts.push(`<text x="24" y="${margin.top + plotHeight / 2}" text-anchor="middle" transform="rotate(-90 24 ${margin.top + plotHeight / 2})" class="axis">${escapeXml(options.yLabel)}</text>`);

  options.series.forEach((series) => {
    const points = series.points.filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y) && point.y > 0);
    if (!points.length) return;
    const pathData = points.map((point, index) => `${index === 0 ? 'M' : 'L'} ${scaleX(point.x).toFixed(2)} ${scaleY(point.y).toFixed(2)}`).join(' ');
    parts.push(`<path d="${pathData}" fill="none" stroke="${series.color}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"${series.dash ? ` stroke-dasharray="${series.dash}"` : ''}/>`);
    if (series.marker !== 'none') {
      for (const point of points) {
        const x = scaleX(point.x);
        const y = scaleY(point.y);
        if (series.marker === 'square') {
          parts.push(`<rect x="${x - 3.5}" y="${y - 3.5}" width="7" height="7" fill="#ffffff" stroke="${series.color}" stroke-width="2"/>`);
        } else {
          parts.push(`<circle cx="${x}" cy="${y}" r="3.4" fill="#ffffff" stroke="${series.color}" stroke-width="2"/>`);
        }
      }
    }
  });

  parts.push(renderLegend(options.series, margin.left + plotWidth + 24, margin.top + 8));
  parts.push(svgFooter());
  return parts.join('\n');
}

function renderDotChart(options: {
  title: string;
  subtitle: string;
  xLabel: string;
  rows: string[];
  series: Array<{ label: string; color: string; values: Array<number | null> }>;
  xScale?: 'linear' | 'log';
  xTicks: number[];
}): string {
  const width = 980;
  const height = 560;
  const margin = { top: 98, right: 215, bottom: 78, left: 190 };
  const plotWidth = width - margin.left - margin.right;
  const rowStep = 78;
  const plotHeight = rowStep * (options.rows.length - 1);
  const yStart = margin.top + 22;
  const xMin = Math.min(...options.xTicks.filter((tick) => tick > 0));
  const xMax = Math.max(...options.xTicks);
  const xLog = options.xScale === 'log';
  const scaleX = (value: number) => {
    const t = xLog
      ? (Math.log(value) - Math.log(xMin)) / (Math.log(xMax) - Math.log(xMin))
      : (value - xMin) / (xMax - xMin);
    return margin.left + t * plotWidth;
  };
  const parts = [svgHeader(width, height), chartTitle(options.title, options.subtitle)];
  parts.push(`<rect x="${margin.left}" y="${margin.top}" width="${plotWidth}" height="${plotHeight + 44}" fill="#ffffff" stroke="${COLORS.grid}"/>`);
  for (const tick of options.xTicks) {
    const x = scaleX(tick);
    parts.push(`<line x1="${x}" y1="${margin.top}" x2="${x}" y2="${margin.top + plotHeight + 44}" stroke="${COLORS.grid}" stroke-width="1"/>`);
    parts.push(`<text x="${x}" y="${margin.top + plotHeight + 74}" text-anchor="middle" class="tick">${formatNumber(tick, tick < 1 ? 2 : 0)}</text>`);
  }
  options.rows.forEach((row, rowIndex) => {
    const y = yStart + rowIndex * rowStep;
    parts.push(`<line x1="${margin.left}" y1="${y}" x2="${margin.left + plotWidth}" y2="${y}" stroke="${COLORS.grid}" stroke-width="1" opacity="0.8"/>`);
    parts.push(`<text x="${margin.left - 18}" y="${y + 5}" text-anchor="end" class="rowlabel">${escapeXml(row)}</text>`);
    options.series.forEach((series, seriesIndex) => {
      const value = series.values[rowIndex];
      if (value === null || !Number.isFinite(value) || value <= 0) return;
      const offset = (seriesIndex - (options.series.length - 1) / 2) * 16;
      const x = scaleX(value);
      parts.push(`<circle cx="${x}" cy="${y + offset}" r="5.5" fill="${series.color}" stroke="#ffffff" stroke-width="1.5"/>`);
      parts.push(`<text x="${x + 8}" y="${y + offset + 4}" class="small">${formatNumber(value, value < 1 ? 2 : 1)}</text>`);
    });
  });
  parts.push(`<text x="${margin.left + plotWidth / 2}" y="${height - 24}" text-anchor="middle" class="axis">${escapeXml(options.xLabel)}</text>`);
  parts.push(renderLegend(options.series.map((series) => ({ ...series, points: [] })), margin.left + plotWidth + 24, margin.top + 4));
  parts.push(svgFooter());
  return parts.join('\n');
}

function renderHorizontalBarChart(options: {
  title: string;
  subtitle: string;
  xLabel: string;
  rows: string[];
  values: number[];
  color: string;
  xMax: number;
  xTicks: number[];
  valueFormat: (value: number) => string;
}): string {
  const width = 900;
  const height = 500;
  const margin = { top: 96, right: 90, bottom: 72, left: 250 };
  const plotWidth = width - margin.left - margin.right;
  const rowStep = 55;
  const scaleX = (value: number) => margin.left + (value / options.xMax) * plotWidth;
  const parts = [svgHeader(width, height), chartTitle(options.title, options.subtitle)];
  for (const tick of options.xTicks) {
    const x = scaleX(tick);
    parts.push(`<line x1="${x}" y1="${margin.top - 8}" x2="${x}" y2="${margin.top + rowStep * options.rows.length}" stroke="${COLORS.grid}"/>`);
    parts.push(`<text x="${x}" y="${margin.top + rowStep * options.rows.length + 28}" text-anchor="middle" class="tick">${formatNumber(tick, 1)}</text>`);
  }
  options.rows.forEach((row, index) => {
    const y = margin.top + index * rowStep;
    const value = options.values[index];
    const barWidth = scaleX(value) - margin.left;
    parts.push(`<text x="${margin.left - 16}" y="${y + 22}" text-anchor="end" class="rowlabel">${escapeXml(row)}</text>`);
    parts.push(`<rect x="${margin.left}" y="${y + 6}" width="${barWidth}" height="24" fill="${options.color}" opacity="0.88"/>`);
    parts.push(`<text x="${margin.left + barWidth + 8}" y="${y + 23}" class="small">${escapeXml(options.valueFormat(value))}</text>`);
  });
  parts.push(`<text x="${margin.left + plotWidth / 2}" y="${height - 24}" text-anchor="middle" class="axis">${escapeXml(options.xLabel)}</text>`);
  parts.push(svgFooter());
  return parts.join('\n');
}

function renderHeatmap(options: {
  title: string;
  subtitle: string;
  rows: string[];
  cols: string[];
  values: Array<Array<number | null>>;
  valueFormat?: (value: number) => string;
  colorMode?: 'lowerIsBetter' | 'higherIsBetter';
}): string {
  const margin = { top: 112, right: 90, bottom: 52, left: 180 };
  const cellW = 180;
  const cellH = 68;
  const width = margin.left + options.cols.length * cellW + margin.right;
  const height = margin.top + options.rows.length * cellH + margin.bottom;
  const values = options.values.flat().filter((value): value is number => value !== null && Number.isFinite(value) && value > 0);
  const minLog = Math.log(Math.min(...values));
  const maxLog = Math.log(Math.max(...values));
  const scaledValue = (value: number | null) => {
    if (value === null || !Number.isFinite(value) || value <= 0) return 0;
    const t = (Math.log(value) - minLog) / Math.max(0.0001, maxLog - minLog);
    return options.colorMode === 'higherIsBetter' ? 1 - t : t;
  };
  const colorFor = (value: number | null) => {
    if (value === null || !Number.isFinite(value) || value <= 0) return '#f8fafc';
    return interpolateColor('#dbeafe', '#b45309', scaledValue(value));
  };
  const textColorFor = (value: number | null) => {
    if (value === null || !Number.isFinite(value) || value <= 0) return COLORS.charcoal;
    return scaledValue(value) > 0.68 ? '#ffffff' : COLORS.charcoal;
  };
  const parts = [svgHeader(width, height), chartTitle(options.title, options.subtitle)];
  options.cols.forEach((col, colIndex) => {
    parts.push(`<text x="${margin.left + colIndex * cellW + cellW / 2}" y="${margin.top - 18}" text-anchor="middle" class="rowlabel">${escapeXml(col)}</text>`);
  });
  options.rows.forEach((row, rowIndex) => {
    parts.push(`<text x="${margin.left - 16}" y="${margin.top + rowIndex * cellH + cellH / 2 + 5}" text-anchor="end" class="rowlabel">${escapeXml(row)}</text>`);
    options.cols.forEach((_col, colIndex) => {
      const value = options.values[rowIndex][colIndex];
      const x = margin.left + colIndex * cellW;
      const y = margin.top + rowIndex * cellH;
      parts.push(`<rect x="${x}" y="${y}" width="${cellW - 8}" height="${cellH - 8}" fill="${colorFor(value)}" stroke="#ffffff" stroke-width="2"/>`);
      const label = value === null || !Number.isFinite(value)
        ? 'n/a'
        : (options.valueFormat ?? ((item: number) => formatNullableCm(item, false)))(value);
      parts.push(`<text x="${x + cellW / 2 - 4}" y="${y + cellH / 2 + 5}" text-anchor="middle" class="heat" style="fill:${textColorFor(value)}">${escapeXml(label)}</text>`);
    });
  });
  parts.push(svgFooter());
  return parts.join('\n');
}

function renderLegend(series: Array<{ label: string; color: string; dash?: string }>, x: number, y: number): string {
  const rows = series.map((item, index) => {
    const rowY = y + index * 22;
    return [
      `<line x1="${x}" y1="${rowY}" x2="${x + 24}" y2="${rowY}" stroke="${item.color}" stroke-width="3"${item.dash ? ` stroke-dasharray="${item.dash}"` : ''}/>`,
      `<text x="${x + 32}" y="${rowY + 5}" class="legend">${escapeXml(item.label)}</text>`,
    ].join('\n');
  });
  return `<g>${rows.join('\n')}</g>`;
}

function svgHeader(width: number, height: number): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img">
<style>
  text { font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: ${COLORS.charcoal}; }
  .title { font-size: 24px; font-weight: 760; }
  .subtitle { font-size: 13px; fill: ${COLORS.slate}; }
  .axis { font-size: 13px; font-weight: 650; fill: ${COLORS.charcoal}; }
  .tick { font-size: 11px; fill: ${COLORS.slate}; font-variant-numeric: tabular-nums; }
  .small { font-size: 11px; fill: ${COLORS.charcoal}; font-variant-numeric: tabular-nums; }
  .legend { font-size: 12px; fill: ${COLORS.charcoal}; }
  .rowlabel { font-size: 13px; font-weight: 650; fill: ${COLORS.charcoal}; }
  .heat { font-size: 14px; font-weight: 750; fill: ${COLORS.charcoal}; font-variant-numeric: tabular-nums; }
  .pointLabel { font-size: 11px; font-weight: 650; fill: ${COLORS.charcoal}; }
  .callout { font-size: 12px; font-weight: 650; fill: ${COLORS.slate}; }
  .callout.strong { fill: ${COLORS.charcoal}; }
  .matrixStatus { font-size: 12px; font-weight: 820; letter-spacing: 0; }
  .matrixValue { font-size: 22px; font-weight: 780; fill: ${COLORS.charcoal}; font-variant-numeric: tabular-nums; }
  .note { font-size: 11px; fill: ${COLORS.slate}; }
</style>
<rect x="0" y="0" width="${width}" height="${height}" fill="#ffffff"/>`;
}

function chartTitle(title: string, subtitle: string): string {
  return `<text x="36" y="42" class="title">${escapeXml(title)}</text>
<text x="36" y="66" class="subtitle">${escapeXml(subtitle)}</text>`;
}

function svgFooter(): string {
  return '</svg>';
}

function titleFromSvg(svg: string): string {
  const match = svg.match(/<text x="36" y="42" class="title">([^<]+)<\/text>/);
  return match ? unescapeXml(match[1]) : 'Chart';
}

function niceTicks(min: number, max: number, count: number): number[] {
  const step = (max - min) / Math.max(1, count - 1);
  return Array.from({ length: count }, (_unused, index) => min + step * index);
}

function range(start: number, end: number, step: number): number[] {
  const values: number[] = [];
  for (let value = start; value <= end + 1e-9; value += step) {
    values.push(Number(value.toFixed(6)));
  }
  return values;
}

function pickSubset<T>(values: T[], count: number, seed: string): T[] {
  const picks = new Set<number>();
  let attempt = 0;
  while (picks.size < Math.min(count, values.length) && attempt < 200) {
    picks.add(Math.floor(seededUnit(`${seed}:${attempt}`) * values.length));
    attempt += 1;
  }
  return [...picks].sort((a, b) => a - b).map((index) => values[index]);
}

function seededUnit(seed: string): number {
  let hash = 2166136261;
  for (let i = 0; i < seed.length; i += 1) {
    hash ^= seed.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  hash += hash << 13;
  hash ^= hash >>> 7;
  hash += hash << 3;
  hash ^= hash >>> 17;
  hash += hash << 5;
  return (hash >>> 0) / 4294967296;
}

function subtract(a: PlainVector, b: PlainVector): PlainVector {
  return { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z };
}

function divide(a: PlainVector, value: number): PlainVector {
  return { x: a.x / value, y: a.y / value, z: a.z / value };
}

function distanceXZ(a: PlainVector, b: PlainVector): number {
  return Math.hypot(a.x - b.x, a.z - b.z);
}

function distance3(a: PlainVector, b: PlainVector): number {
  return Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z);
}

function average(values: number[]): number {
  return values.reduce((sum, value) => sum + value, 0) / Math.max(1, values.length);
}

function median(values: number[]): number | null {
  const finite = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!finite.length) return null;
  const middle = Math.floor(finite.length / 2);
  return finite.length % 2 === 1 ? finite[middle] : (finite[middle - 1] + finite[middle]) / 2;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

function formatNullableCm(value: number | null | undefined, withUnit = true): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'n/a';
  return `${formatNumber(value, value < 1 ? 2 : 1)}${withUnit ? 'cm' : ''}`;
}

function formatRmsTick(value: number): string {
  if (value >= 1) return '1';
  if (value >= 0.1) return '0.1';
  if (value >= 0.01) return '0.01';
  return '0.001';
}

function stripUnitLabel(value: string): string {
  return value.replace(/cm|px/g, '');
}

function formatNumber(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return 'n/a';
  return value.toLocaleString('en-US', {
    minimumFractionDigits: value === 0 ? 0 : Math.min(digits, 2),
    maximumFractionDigits: digits,
  });
}

function interpolateColor(start: string, end: string, t: number): string {
  const s = hexToRgb(start);
  const e = hexToRgb(end);
  const clamped = clamp(t, 0, 1);
  const rgb = s.map((value, index) => Math.round(value + (e[index] - value) * clamped));
  return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
}

function hexToRgb(hex: string): [number, number, number] {
  const value = hex.replace('#', '');
  return [
    Number.parseInt(value.slice(0, 2), 16),
    Number.parseInt(value.slice(2, 4), 16),
    Number.parseInt(value.slice(4, 6), 16),
  ];
}

function escapeXml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function unescapeXml(value: string): string {
  return value
    .replaceAll('&quot;', '"')
    .replaceAll('&gt;', '>')
    .replaceAll('&lt;', '<')
    .replaceAll('&amp;', '&');
}

await main();
