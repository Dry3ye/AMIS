import type { Rule } from "./Studio";

export const extras = {
  average: ["off","sma20"],
  oscillator: ["off","cutler14"],
  bias: ["off", "M15", "H1"],
  structure: ["off", "bos", "choch"],
  zone: ["off", "retest"],
  stop_mode: ["atr", "candle"],
  management: ["fixed", "breakeven", "half", "half_be"],
};
type Slot = keyof typeof extras | "location";
const slots: {key: Slot; title: string; values: string[]; labels: string[]}[] = [
  {key:"average",title:"Moving average",values:extras.average,labels:["No average","SMA20 · follow trend"]},
  {key:"oscillator",title:"Oscillator",values:extras.oscillator,labels:["No oscillator","Cutler RSI14 · 30/70"]},
  {key: "bias", title: "Higher timeframe", values: extras.bias, labels: ["No bias","M15 body","H1 body"]},
  {key: "structure", title: "Structure", values: extras.structure, labels: ["Any structure","BOS","CHoCH"]},
  {key: "zone", title: "Supply and demand", values: extras.zone, labels: ["Any zone","Zone retest"]},
  {key: "location", title: "Range location", values: ["any","value","extension"], labels: ["Any price","Buy discount · sell premium","Buy premium · sell discount"]},
  {key: "stop_mode", title: "Initial stop", values: extras.stop_mode, labels: ["ATR distance","Signal wick"]},
  {key: "management", title: "Manage at 1R", values: extras.management, labels: ["Fixed exit","Break-even","Take half","Half + break-even"]},
];

export function RuleBoard({rule, change, locked}: {rule: Rule; change: (rule: Rule) => void; locked: boolean}) {
  function select(key: Slot, value: string) {
    if (locked) return;
    const next = {...rule, [key]: value};
    if (key !== "location" && value === extras[key][0]) delete next[key];
    if (key === "stop_mode" && value === "candle") next.stop_atr = 1.5;
    change(next);
  }
  return (
    <section className="rule-board" aria-label="Strategy blocks">
      <div className="eyebrow">STRATEGY BLOCKS</div>
      <p className="study-caption">Click a block or drag it into the active rule below. Selected context filters apply together at setup.</p>
      <div className="rule-palette">
        {slots.map(({key, title, values, labels}) => (
          <div key={key} role="group" aria-label={title}>
            <strong>{title}</strong>
            {values.map((v,i) => (
              <button type="button" key={v} draggable={!locked}
                aria-pressed={(rule[key] ?? values[0]) === v}
                onClick={() => select(key,v)}
                onDragStart={(event) => event.dataTransfer.setData("application/x-amis-rule",key+"/"+v)}>
                {labels[i]}
              </button>
            ))}
          </div>
        ))}
      </div>
      <div className="rule-drop" aria-live="polite"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          const data=event.dataTransfer.getData("application/x-amis-rule");
          for (const slot of slots) {
            const value=slot.values.find(v => slot.key+"/"+v===data);
            if (value) select(slot.key,value);
          }
        }}>
        <strong>Active rule</strong>
        {slots.slice(0,4).map(s => <span key={s.key}>{s.labels[s.values.indexOf(rule[s.key] ?? s.values[0])]}</span>)}
        <b>→ {rule.trigger}{rule.confirmation && " → "+rule.confirmation} →</b>
        {slots.slice(4).map(s => <span key={s.key}>{s.labels[s.values.indexOf(rule[s.key] ?? s.values[0])]}</span>)}
        <b>{rule.target_r}R</b>
      </div>
      <p className="study-caption">
        {rule.average && "Buy above SMA20 and sell below it. "}
        {rule.oscillator && "Buy at Cutler RSI14 ≤ 30 and sell at ≥ 70. "}
        {rule.bias && "Bias follows the previous complete UTC candle. "}
        {rule.structure && "BOS repeats the prior five-bar break direction. CHoCH reverses it. "}
        {rule.zone && "Require a touch of the last opposing candle before a directional break. "}
        {rule.stop_mode === "candle" && "Signal wick plus 0.15 ATR. Minimum 0.7 ATR. Skip above 2.51 ATR. "}
        {rule.management && "Final target must exceed 1R. Half exits require a divisible position. Break-even starts next bar at entry before costs."}
      </p>
    </section>
  );
}
