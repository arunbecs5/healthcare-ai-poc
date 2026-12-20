type SimulationCase = {
  id: string;
  case_name: string;
  difficulty_level: string;
  patient_name: string;
  patient_age: number;
  patient_gender: string;
  visible_description: string;
};

export function SimulationCaseCard({
  item,
  busy,
  onStart,
}: {
  item: SimulationCase;
  busy: boolean;
  onStart: (caseId: string) => void;
}) {
  return (
    <article className="flex flex-col rounded-2xl border border-line bg-white p-5 shadow-card">
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-lg font-extrabold text-ink">{item.case_name}</h2>
        <span className="rounded-full bg-mist px-3 py-1 text-xs font-semibold text-tideDark">{item.difficulty_level}</span>
      </div>
      <p className="mt-2 text-sm text-[#3d4f69]">
        {item.patient_name} · {item.patient_age} years · {item.patient_gender}
      </p>
      <p className="mt-3 flex-1 text-sm leading-6 text-slate-600">{item.visible_description}</p>
      <button
        type="button"
        className="mt-4 rounded-lg bg-tide px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
        disabled={busy}
        onClick={() => onStart(item.id)}
      >
        Start simulation
      </button>
    </article>
  );
}

export type { SimulationCase };
