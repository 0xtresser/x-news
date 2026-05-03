interface ScoreFilterProps {
  label: string;
  value: number | undefined;
  onChange: (value: number | undefined) => void;
}

export function ScoreFilter({ label, value, onChange }: ScoreFilterProps) {
  return (
    <label className="flex flex-col gap-1.5 text-[11px] min-w-32">
      <span className="term-muted uppercase tracking-wider">// {label}</span>
      <input
        type="number"
        min={0}
        max={10}
        step={0.1}
        value={value ?? ""}
        onChange={(event) => {
          const next = event.target.value;
          onChange(next === "" ? undefined : Number(next));
        }}
        placeholder="0.0 - 10.0"
        className="term-input px-2.5 py-1.5 text-[12px]"
      />
    </label>
  );
}
