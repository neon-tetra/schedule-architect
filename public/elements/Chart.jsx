// Schedule Architect charts: summary, coverage, heatmap, comparison and schedule. Data comes from core/charts.py.
import { useEffect, useRef, useState } from "react"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"

// neon-tetra tokens
const INK = "#1A2350"
const INK_2 = "#5E6575"
const DORSAL = "#2F4FC4"
const AQUA = "#3CC6E0"
const AQUA_TEXT = "#0E7C93"
const AQUA_WASH = "#E6F6FA"
const AQUA_TINT = "#C6EEF6"
const RED = "#E8262A"
const RED_TEXT = "#C8191E"
const BELLY = "#B9BFCB"
const LINE = "#DDE1E8"
const PANEL = "#F1F3F6"
const SANS = '"Inter", system-ui, sans-serif'
const MONO = '"JetBrains Mono", ui-monospace, Consolas, monospace'
const HEAT = ["#FBD5D6", "#F49A9C", RED, "#9E1216"] // one hue, light to dark

const number = (value) => Number(value.toFixed(2)).toString()
const signed = (value) => (value > 0 ? "+" : "") + number(value)

function useWidth() {
  const ref = useRef(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}

// ── shared pieces ──────────────────────────────────────────────────────────

function Card({ title, subtitle, control, children }) {
  return (
    <div style={{ width: "100%", minWidth: 0, boxSizing: "border-box", background: "#FFFFFF", border: `1px solid ${LINE}`, padding: 20, fontFamily: SANS, color: INK }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
        <div>
          <div style={{ fontSize: 17, fontWeight: 600 }}>{title}</div>
          <div style={{ fontSize: 13, color: INK_2, marginTop: 2 }}>{subtitle}</div>
        </div>
        {control}
      </div>
      {children}
    </div>
  )
}

function Menu({ value, options, onChange }) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger style={{ width: 190, height: 34 }}><SelectValue /></SelectTrigger>
      <SelectContent>
        {options.map((o) => <SelectItem key={o.id} value={o.id}>{o.name}</SelectItem>)}
      </SelectContent>
    </Select>
  )
}

function Switcher({ value, options, onChange }) {
  return (
    <Tabs value={value} onValueChange={onChange} style={{ marginTop: 14 }}>
      <TabsList>
        {options.map((o) => <TabsTrigger key={o.id} value={o.id}>{o.name}</TabsTrigger>)}
      </TabsList>
    </Tabs>
  )
}

function Legend({ items }) {
  return (
    <div style={{ display: "flex", gap: 16, alignItems: "center", margin: "16px 0 8px", fontSize: 12, color: INK_2, flexWrap: "wrap" }}>
      {items.map((item) => (
        <span key={item.label} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: item.line ? 14 : 10, height: item.line ? 2 : 10, background: item.color, border: item.hollow ? `2px solid ${INK_2}` : "none", boxSizing: "border-box" }} />
          {item.label}
        </span>
      ))}
    </div>
  )
}

// detail for whatever is hovered; keeps its line so nothing jumps
function Readout({ children, hint }) {
  return (
    <div style={{ minHeight: 20, marginTop: 10, fontSize: 12, fontFamily: MONO, color: children ? INK : INK_2 }}>
      {children || hint}
    </div>
  )
}

// ── coverage ───────────────────────────────────────────────────────────────

const COVERAGE_SERIES = [
  { key: "covered", label: "Covered", color: AQUA },
  { key: "short", label: "Short", color: RED },
  { key: "surplus", label: "Surplus", color: LINE },
]

function CoveragePlot({ rows, width, hover, setHover }) {
  const LEFT = 30, TOP = 8, BOTTOM = 24, HEIGHT = 220
  const peak = Math.max(1, ...rows.map((r) => r.covered + r.short + r.surplus))
  const every = peak <= 6 ? 1 : peak <= 14 ? 2 : peak <= 35 ? 5 : 10
  const top = Math.ceil(peak / every) * every
  const step = (width - LEFT) / rows.length
  const bar = Math.min(24, step - 6)
  const y = (value) => TOP + HEIGHT - (value * HEIGHT) / top
  const ticks = Array.from({ length: top / every + 1 }, (_, i) => i * every)

  return (
    <svg width={width} height={TOP + HEIGHT + BOTTOM} style={{ display: "block" }}>
      {ticks.map((tick) => (
        <g key={tick}>
          <line x1={LEFT} x2={width} y1={y(tick) + 0.5} y2={y(tick) + 0.5} stroke={LINE} />
          <text x={LEFT - 10} y={y(tick) + 4} textAnchor="end" fontFamily={MONO} fontSize="11" fill={INK_2}>{tick}</text>
        </g>
      ))}
      {rows.map((row, i) => {
        const x = LEFT + i * step + (step - bar) / 2
        let base = 0
        return (
          <g key={row.label} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <rect x={LEFT + i * step} y={TOP} width={step} height={HEIGHT + BOTTOM} fill={hover === i ? AQUA_WASH : "transparent"} />
            {COVERAGE_SERIES.map((s) => {
              const from = base
              base += row[s.key]
              if (row[s.key] <= 0.001) return null
              const gap = from > 0 ? 2 : 0 // white gap between stacked segments
              return <rect key={s.key} x={x} y={y(base)} width={bar} height={Math.max(1, y(from) - y(base) - gap)} fill={s.color} />
            })}
            <line x1={x - 4} x2={x + bar + 4} y1={y(row.covered + row.short)} y2={y(row.covered + row.short)} stroke={INK} strokeWidth="2" />
            <text x={LEFT + i * step + step / 2} y={TOP + HEIGHT + 17} textAnchor="middle" fontFamily={MONO} fontSize="11" fill={INK_2}>{row.label}</text>
          </g>
        )
      })}
    </svg>
  )
}

function Coverage() {
  const [ref, width] = useWidth()
  const [queue, setQueue] = useState(props.queue)
  const [day, setDay] = useState(props.day)
  const [hover, setHover] = useState(null)
  const data = props.slices[`${queue}|${day}`]
  const row = hover === null ? null : data.rows[hover]
  const queueName = props.queues.find((q) => q.id === queue).name

  return (
    <Card
      title={`${queueName} coverage, ${day === "week" ? "daily average" : day}`}
      subtitle={`${props.run}. ${number(data.short)} agent hours short of ${number(data.required)} required. Service level ${data.service_level}%.`}
      control={<Menu value={queue} options={props.queues} onChange={setQueue} />}
    >
      <Switcher value={day} options={props.days} onChange={setDay} />
      <Legend items={[...COVERAGE_SERIES, { label: "Required", color: INK, line: true }]} />
      <div ref={ref} style={{ width: "100%", overflow: "hidden" }}>
        {width > 0 && <CoveragePlot rows={data.rows} width={width} hover={hover} setHover={setHover} />}
      </div>
      <Readout hint="Average agents in each hour. The 19:00 column covers 19:00 to 19:30.">
        {row && `${row.label}:00  required ${number(row.covered + row.short)}  scheduled ${number(row.covered + row.surplus)}  short ${number(row.short)}  surplus ${number(row.surplus)}`}
      </Readout>
    </Card>
  )
}

// ── heatmap ────────────────────────────────────────────────────────────────

function Heatmap() {
  const [ref, width] = useWidth()
  const [selected, setSelected] = useState(props.selected)
  const [hover, setHover] = useState(null)
  const grid = props.grids[selected]
  const peak = Math.max(0, ...grid.rows.flatMap((r) => r.cells.map((c) => c.short)))
  // four equal bands up to this grid's largest cell, in quarter hours
  const band = Math.max(0.25, Math.ceil(peak) / 4)
  const shade = (value) => (value <= 0 ? PANEL : HEAT[Math.min(3, Math.ceil(value / band) - 1)])
  const labelWidth = Math.max(...grid.rows.map((r) => r.name.length)) > 4 ? 124 : 38
  const step = (width - labelWidth) / grid.columns.length
  const cell = Math.max(8, step - 3)
  const rowHeight = Math.min(34, cell) + 3
  const cellHover = hover && grid.rows[hover[0]] && grid.rows[hover[0]].cells[hover[1]]
  const legend = [
    { label: "None", color: PANEL },
    ...HEAT.map((color, i) => ({ label: `${i === 0 ? "up to" : i === 3 ? "over" : "to"} ${number(band * (i === 3 ? 3 : i + 1))}`, color })),
  ]
  const control = props.selector === "menu" ? <Menu value={selected} options={props.tabs} onChange={setSelected} /> : null

  return (
    <Card title={props.title} subtitle={`${props.run}. Darker squares are further short of the requirement.`} control={control}>
      {props.selector === "tabs" && <Switcher value={selected} options={props.tabs} onChange={setSelected} />}
      <Legend items={legend} />
      <div ref={ref} style={{ width: "100%", overflow: "hidden" }}>
        {width > 0 && (
          <svg width={width} height={grid.rows.length * rowHeight + 22} style={{ display: "block" }}>
            {grid.rows.map((row, r) => (
              <g key={row.id}>
                <text x={0} y={r * rowHeight + rowHeight / 2 + 3} fontFamily={SANS} fontSize="12" fontWeight={row.id === props.highlight ? 600 : 400} fill={row.id === props.highlight ? INK : INK_2}>{row.name}</text>
                {row.cells.map((c, i) => (
                  <rect key={i} x={labelWidth + i * step} y={r * rowHeight} width={cell} height={rowHeight - 3} fill={shade(c.short)}
                    stroke={hover && hover[0] === r && hover[1] === i ? INK : "none"} strokeWidth="2"
                    onMouseEnter={() => setHover([r, i])} onMouseLeave={() => setHover(null)} />
                ))}
              </g>
            ))}
            {grid.columns.map((label, i) => (
              <text key={label} x={labelWidth + i * step + cell / 2} y={grid.rows.length * rowHeight + 14} textAnchor="middle" fontFamily={MONO} fontSize="11" fill={INK_2}>{label}</text>
            ))}
          </svg>
        )}
      </div>
      <Readout hint="Hover a square for detail, in agent hours.">
        {cellHover && `${grid.rows[hover[0]].name} ${grid.columns[hover[1]]}:00  short ${number(cellHover.short)}  required ${number(cellHover.required)}  scheduled ${number(cellHover.scheduled)}`}
      </Readout>
    </Card>
  )
}

// ── comparison ─────────────────────────────────────────────────────────────

const MEASURES = {
  short: { id: "short", name: "Short hours", unit: "", better: -1 },
  service_level: { id: "service_level", name: "Service level", unit: "%", better: 1 },
}

function Comparison() {
  const [ref, width] = useWidth()
  const [measure, setMeasure] = useState("service_level")
  const { better, unit } = MEASURES[measure]
  const rows = [...props.rows, props.total]
  const values = rows.map((r) => [r[`${measure}_before`], r[measure]])
  // a total of short hours would dwarf its parts, so it stays off the shared scale
  const scaled = measure === "short" ? values.slice(0, -1) : values
  const top = measure === "service_level" ? 100 : Math.max(1, ...scaled.flat()) * 1.05
  const LABEL = 124, FIGURES = 190, ROW = 30, HEAD = 18
  const plot = Math.max(60, width - LABEL - FIGURES - 16)
  const x = (value) => LABEL + (Math.min(value, top) / top) * plot
  const tone = (change) => (Math.abs(change) < 0.005 ? INK_2 : change * better > 0 ? AQUA_TEXT : RED_TEXT)

  return (
    <Card title={props.title} subtitle={`Before: ${props.before}. After: ${props.after}.`}>
      <Switcher value={measure} options={Object.values(MEASURES)} onChange={setMeasure} />
      <Legend items={[
        { label: "Before", color: "#FFFFFF", hollow: true },
        { label: "After", color: AQUA },
        ...(measure === "service_level" ? [{ label: `${props.target}% target`, color: INK, line: true }] : []),
      ]} />
      <div ref={ref} style={{ width: "100%", overflow: "hidden" }}>
        {width > 0 && (
          <svg width={width} height={rows.length * ROW + HEAD + 8} style={{ display: "block" }}>
            {measure === "service_level" && (
              <line x1={x(props.target)} x2={x(props.target)} y1={HEAD - 6} y2={rows.length * ROW + HEAD - ROW} stroke={INK} />
            )}
            {rows.map((row, i) => {
              const [before, after] = values[i]
              const total = i === rows.length - 1
              const middle = HEAD + i * ROW + ROW / 2 - 6
              const change = after - before
              return (
                <g key={row.name}>
                  {total && <line x1={0} x2={width} y1={middle - ROW / 2} y2={middle - ROW / 2} stroke={LINE} />}
                  <text x={0} y={middle + 4} fontFamily={SANS} fontSize="12" fontWeight={total ? 600 : 400} fill={total ? INK : INK_2}>{row.name}</text>
                  {!(total && measure === "short") && (
                    <g>
                      <line x1={x(0)} x2={x(top)} y1={middle} y2={middle} stroke={PANEL} />
                      <line x1={x(before)} x2={x(after)} y1={middle} y2={middle} stroke={BELLY} strokeWidth="3" />
                      <rect x={x(before) - 5} y={middle - 5} width="10" height="10" fill="#FFFFFF" stroke={INK_2} strokeWidth="2" />
                      <rect x={x(after) - 5} y={middle - 5} width="10" height="10" fill={AQUA} />
                    </g>
                  )}
                  <text x={width - 62} y={middle + 4} textAnchor="end" fontFamily={MONO} fontSize="12" fill={INK}>{`${number(before)}${unit} → ${number(after)}${unit}`}</text>
                  <text x={width} y={middle + 4} textAnchor="end" fontFamily={MONO} fontSize="12" fontWeight="600" fill={tone(change)}>{signed(change)}</text>
                </g>
              )
            })}
          </svg>
        )}
      </div>
      <Readout hint={measure === "short" ? "Agent hours short of the requirement. Lower is better." : "Estimated share of calls answered within 20 seconds. Higher is better."} />
    </Card>
  )
}

// ── summary ────────────────────────────────────────────────────────────────

function Stat({ label, value, note, alert }) {
  return (
    <div style={{ flex: "1 1 160px", border: `1px solid ${LINE}`, padding: "12px 14px" }}>
      <div style={{ fontSize: 12, color: INK_2 }}>{label}</div>
      <div style={{ fontSize: 30, fontWeight: 600, lineHeight: 1.25, marginTop: 2 }}>{value}</div>
      <div style={{ fontSize: 12, color: alert ? RED_TEXT : INK_2 }}>{note}</div>
    </div>
  )
}

function Summary() {
  const [ref, width] = useWidth()
  const { total, rows, target, level } = props
  const gap = total.service_level - target
  const LABEL = 124, FIGURES = 150, ROW = 28
  const plot = Math.max(60, width - LABEL - FIGURES - 16)
  const x = (value) => LABEL + (value / 100) * plot

  return (
    <Card title={props.title} subtitle={`${props.run}. ${total.calls.toLocaleString()} forecast calls.`}>
      <div style={{ display: "flex", gap: 10, marginTop: 14, flexWrap: "wrap" }}>
        <Stat label="Service level" value={`${total.service_level}%`} alert={gap < 0}
          note={`${number(Math.abs(Number(gap.toFixed(1))))} points ${gap < 0 ? "below" : "above"} the ${target}% target`} />
        <Stat label="Short agent hours" value={number(total.short)} note={`of ${number(total.required)} required`} />
        <Stat label="Half hours on target" value={`${total.met_target}%`} note="counted per queue" />
      </div>
      <Legend items={[
        { label: "On target", color: AQUA },
        { label: "Below target", color: RED },
        { label: `${target}% target`, color: INK, line: true },
      ]} />
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: INK_2, margin: "4px 0" }}>
        <span>Service level by {level}</span><span>short hours</span>
      </div>
      <div ref={ref} style={{ width: "100%", overflow: "hidden" }}>
        {width > 0 && (
          <svg width={width} height={rows.length * ROW + 4} style={{ display: "block" }}>
            {rows.map((row, i) => {
              const middle = i * ROW + ROW / 2
              return (
                <g key={row.name}>
                  <text x={0} y={middle + 4} fontFamily={SANS} fontSize="12" fill={INK_2}>{row.name}</text>
                  <rect x={LABEL} y={middle - 8} width={plot} height="16" fill={PANEL} />
                  <rect x={LABEL} y={middle - 8} width={Math.max(0, x(row.service_level) - LABEL)} height="16" fill={row.service_level >= target ? AQUA : RED} />
                  <text x={LABEL + plot + 62} y={middle + 4} textAnchor="end" fontFamily={MONO} fontSize="12" fill={INK}>{`${row.service_level}%`}</text>
                  <text x={width} y={middle + 4} textAnchor="end" fontFamily={MONO} fontSize="12" fill={INK_2}>{number(row.short)}</text>
                </g>
              )
            })}
            <line x1={x(target)} x2={x(target)} y1={0} y2={rows.length * ROW} stroke={INK} strokeWidth="2" />
          </svg>
        )}
      </div>
    </Card>
  )
}

// ── schedule ───────────────────────────────────────────────────────────────

const shortName = (name) => (name ? name.split(" ")[0] : "")

// what a cell code means, given the queue filter ("mine" is the highlighted work)
function cellStyle(code, shift, queue) {
  if (!code || code === "L") return null
  const letter = code.toUpperCase()
  const isBreak = code !== letter
  const assigned = letter === "P" ? shift.primary : letter === "S" ? shift.secondary : null
  let color = BELLY
  if (queue === "all") color = letter === "P" ? AQUA : letter === "S" ? DORSAL : BELLY
  else if (assigned === queue) color = AQUA
  return { color, isBreak, mine: queue === "all" || assigned === queue }
}

// a work square; a break keeps the bottom half, since half of that half hour is still worked
function Cell({ x, y, width, height, style, code }) {
  if (code === "L") {
    return (
      <g>
        <rect x={x + 0.5} y={y + 0.5} width={width - 1} height={height - 1} fill="#FFFFFF" stroke={BELLY} />
        <rect x={x + width / 2 - 2} y={y + height / 2 - 2} width="4" height="4" fill={INK_2} />
      </g>
    )
  }
  if (!style) return <rect x={x} y={y} width={width} height={height} fill={PANEL} />
  if (!style.isBreak) return <rect x={x} y={y} width={width} height={height} fill={style.color} />
  return (
    <g>
      <rect x={x + 0.5} y={y + 0.5} width={width - 1} height={height - 1} fill="#FFFFFF" stroke={style.color} />
      <rect x={x} y={y + height / 2} width={width} height={height / 2} fill={style.color} />
    </g>
  )
}

function Timeline({ shifts, day, queue, width, setHover, hover }) {
  const LABEL = 180, BARS = 84, ROW = 22, COUNT = 17
  const times = props.times
  const step = (width - LABEL) / times.length
  const cell = Math.max(4, step - 2)
  const working = shifts.filter((s) => s.days[day])

  // heads in each half hour, from the shifts working that day
  const totals = times.map((_, i) => {
    const total = { working: 0, onBreak: 0, lunch: 0 }
    working.forEach((s) => {
      const code = s.cells[i]
      if (code === "L") total.lunch += s.agents
      const style = cellStyle(code, s, queue)
      if (style && style.mine) total[style.isBreak ? "onBreak" : "working"] += s.agents
    })
    return total
  })
  const peak = Math.max(1, ...totals.map((t) => t.working + t.onBreak + t.lunch))
  const unit = BARS / peak
  const countTop = BARS + 10
  const rowsTop = countTop + 3 * COUNT + 26
  const height = rowsTop + working.length * ROW + 4
  const column = (i) => LABEL + i * step

  const counts = [
    { key: "working", label: "Working" },
    { key: "onBreak", label: "On break" },
    { key: "lunch", label: "At lunch" },
  ]

  return (
    <svg width={width} height={height} style={{ display: "block" }} onMouseLeave={() => setHover(null)}>
      {hover && <rect x={column(hover.slot) - 1} y={0} width={step} height={height} fill={AQUA_WASH} />}
      <text x={0} y={12} fontFamily={SANS} fontSize="12" fontWeight="600" fill={INK}>Heads scheduled</text>
      <text x={0} y={28} fontFamily={MONO} fontSize="11" fill={INK_2}>{`peak ${peak}`}</text>
      {totals.map((t, i) => {
        let base = BARS
        return (
          <g key={i} onMouseEnter={() => setHover({ slot: i, total: t })}>
            <rect x={column(i)} y={0} width={step} height={rowsTop - 8} fill="transparent" />
            {[[t.working, AQUA], [t.onBreak, AQUA_TINT], [t.lunch, LINE]].map(([value, color], k) => {
              if (!value) return null
              const size = value * unit
              base -= size
              return <rect key={k} x={column(i)} y={base} width={cell} height={Math.max(1, size - (k ? 1 : 0))} fill={color} />
            })}
            {counts.map((c, k) => (
              <text key={c.key} x={column(i) + cell / 2} y={countTop + k * COUNT + 10} textAnchor="middle" fontFamily={MONO} fontSize="10" fill={t[c.key] ? INK : BELLY}>{t[c.key]}</text>
            ))}
          </g>
        )
      })}
      {counts.map((c, k) => (
        <text key={c.key} x={0} y={countTop + k * COUNT + 10} fontFamily={SANS} fontSize="12" fill={INK_2}>{c.label}</text>
      ))}
      <line x1={0} x2={width} y1={rowsTop - 19} y2={rowsTop - 19} stroke={LINE} />
      {times.map((time, i) => time.endsWith(":00") && (
        <text key={time} x={column(i)} y={rowsTop - 6} fontFamily={MONO} fontSize="10" fill={INK_2}>{time.slice(0, 2)}</text>
      ))}
      {working.map((s, r) => {
        const y = rowsTop + r * ROW
        return (
          <g key={s.id}>
            <text x={0} y={y + 12} fontFamily={MONO} fontSize="11" fontWeight="600" fill={INK}>{s.id}</text>
            <text x={18} y={y + 12} fontFamily={SANS} fontSize="11.5" fill={INK_2}>{s.label}</text>
            <text x={LABEL - 10} y={y + 12} textAnchor="end" fontFamily={MONO} fontSize="11" fill={INK}>{`×${s.agents}`}</text>
            {s.cells.map((code, i) => (
              <g key={i} onMouseEnter={() => setHover({ slot: i, shift: s })}>
                <Cell x={column(i)} y={y} width={cell} height={ROW - 6} code={code} style={cellStyle(code, s, queue)} />
              </g>
            ))}
          </g>
        )
      })}
    </svg>
  )
}

// each distinct set of hours, breaks and lunch, with heads by day
function ShiftTypes({ shifts }) {
  const types = new Map()
  shifts.forEach((s) => {
    const key = [s.from, s.to, ...s.breaks, ...s.lunch].join()
    if (!types.has(key)) types.set(key, { ...s, key, ids: [], heads: [0, 0, 0, 0, 0, 0, 0], agents: 0 })
    const type = types.get(key)
    type.ids.push(s.id)
    type.agents += s.agents
    s.days.forEach((works, d) => { if (works) type.heads[d] += s.agents })
  })
  const rows = [...types.values()]
  const totals = props.days.map((_, d) => rows.reduce((sum, r) => sum + r.heads[d], 0))
  const th = { fontWeight: 500, color: INK_2, textAlign: "left", padding: "6px 8px 6px 0", borderBottom: `1px solid ${LINE}` }
  const td = { padding: "5px 8px 5px 0", borderBottom: `1px solid ${LINE}`, fontFamily: MONO, whiteSpace: "nowrap" }
  const tile = (value) => ({ display: "inline-block", width: 26, lineHeight: "22px", textAlign: "center", background: value ? AQUA_TINT : PANEL, color: value ? INK : BELLY })

  return (
    <div style={{ overflowX: "auto", marginTop: 14 }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
        <thead>
          <tr>
            {["Hours", "Breaks", "Lunch", "Shifts"].map((h) => <th key={h} style={th}>{h}</th>)}
            {props.days.map((d) => <th key={d} style={{ ...th, textAlign: "center", padding: "6px 1px" }}>{d.slice(0, 2)}</th>)}
            <th style={{ ...th, textAlign: "right", paddingRight: 0 }}>Agent days</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <td style={{ ...td, fontWeight: 600 }}>{`${r.from}–${r.to}`}</td>
              <td style={td}>{r.breaks.join(" · ")}</td>
              <td style={td}>{r.lunch.join(" · ")}</td>
              <td style={{ ...td, whiteSpace: "normal" }}>{r.ids.join(" ")}</td>
              {r.heads.map((value, d) => <td key={d} style={{ ...td, padding: "3px 1px", textAlign: "center" }}><span style={tile(value)}>{value}</span></td>)}
              <td style={{ ...td, textAlign: "right", paddingRight: 0 }}>{r.agents}</td>
            </tr>
          ))}
          <tr>
            <td style={{ ...td, fontFamily: SANS, fontWeight: 600, borderBottom: "none" }} colSpan={4}>Heads working each day</td>
            {totals.map((value, d) => <td key={d} style={{ ...td, textAlign: "center", fontWeight: 600, borderBottom: "none", padding: "5px 1px" }}>{value}</td>)}
            <td style={{ ...td, textAlign: "right", fontWeight: 600, borderBottom: "none", paddingRight: 0 }}>{rows.reduce((sum, r) => sum + r.agents, 0)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

// A to Z, then AA, AB and so on
const shiftId = (i) => (i >= 26 ? shiftId(Math.floor(i / 26) - 1) : "") + String.fromCharCode(65 + (i % 26))

function Schedule() {
  const [ref, width] = useWidth()
  const [queue, setQueue] = useState(props.queue)
  const [day, setDay] = useState(props.day)
  const [view, setView] = useState("timeline")
  const [hover, setHover] = useState(null)
  const names = Object.fromEntries(props.queues.map((q) => [q.id, q.name]))
  // shifts keep their letter whatever the filter
  const lettered = props.shifts.map((s, i) => ({
    ...s,
    id: shiftId(i),
    label: [s.primary, s.secondary].filter(Boolean).map((q) => shortName(names[q])).join(" + "),
  }))
  const shifts = lettered.filter((s) => queue === "all" || s.primary === queue || s.secondary === queue)
  const dayIndex = props.days.indexOf(day)
  const heads = shifts.filter((s) => s.days[dayIndex]).reduce((sum, s) => sum + s.agents, 0)
  const queueName = names[queue]
  const who = queue === "all" ? "agents" : `${queueName}-skilled agents`

  const legend = [
    ...(queue === "all"
      ? [{ label: "Primary queue", color: AQUA }, { label: "Secondary queue", color: DORSAL }]
      : [{ label: `On ${queueName}`, color: AQUA }, { label: "Other queue", color: BELLY }]),
    { label: "Break (half square)", color: `linear-gradient(#FFFFFF 50%, ${AQUA} 50%)` },
    { label: "Lunch", color: "#FFFFFF", hollow: true },
  ]

  const readout = () => {
    if (!hover) return null
    const from = props.times[hover.slot]
    const s = hover.shift
    if (s) return `${s.id} ×${s.agents}  ${s.from}–${s.to}  breaks ${s.breaks.join(", ")}  lunch ${s.lunch.join(", ")}`
    const t = hover.total
    return `from ${from}  working ${t.working}  on break ${t.onBreak}  at lunch ${t.lunch}`
  }

  return (
    <Card
      title={`${queueName} schedule${view === "timeline" ? `, ${day}` : ""}`}
      subtitle={view === "timeline" ? `${props.run}. ${heads} ${who} working this day.` : `${props.run}. Every distinct shift, with heads by day.`}
      control={<Menu value={queue} options={props.queues} onChange={setQueue} />}
    >
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        <Switcher value={view} options={[{ id: "timeline", name: "Timeline" }, { id: "types", name: "Shift types" }]} onChange={setView} />
        {view === "timeline" && <Switcher value={day} options={props.days.map((d) => ({ id: d, name: d.slice(0, 3) }))} onChange={setDay} />}
      </div>
      <div ref={ref} style={{ width: "100%", overflow: "hidden" }}>
        {view === "timeline" && (
          <div>
            <Legend items={legend} />
            {width > 0 && <Timeline shifts={shifts} day={dayIndex} queue={queue} width={width} hover={hover} setHover={setHover} />}
            <Readout hint="Rows are shifts, with the number of agents on each. A break is 15 minutes within its half hour.">{readout()}</Readout>
          </div>
        )}
        {view === "types" && <ShiftTypes shifts={shifts} />}
      </div>
    </Card>
  )
}

const CHARTS = { coverage: Coverage, heatmap: Heatmap, comparison: Comparison, summary: Summary, schedule: Schedule }

export default function Chart() {
  const Body = CHARTS[props.kind]
  return <Body />
}
