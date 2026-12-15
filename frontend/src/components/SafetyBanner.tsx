export function SafetyBanner() {
  return (
    <div className="shrink-0 border-b border-[#A6F4C5] bg-mist px-5 py-2 text-[13px] leading-5 text-[#054F31]" data-testid="safety-banner">
      <strong className="font-semibold">Training proof of concept.</strong> Not for diagnosis, treatment, or triage.
      Do not enter real patient information. Indexed files are reference material, and urgent symptoms should go to local emergency services.
    </div>
  );
}
