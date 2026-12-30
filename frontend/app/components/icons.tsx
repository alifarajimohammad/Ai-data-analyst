// PRISM logo: one incoming signal beam refracted by a prism into three rays (network data -> insight).
// The same drawing is the favicon (public/favicon.svg); keep the two in sync.
export function PrismGlyph({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" fill="none" aria-hidden="true">
      <path d="M3 29.5 L17.5 25.5" stroke="currentColor" strokeWidth="3.2" strokeLinecap="round" opacity=".55" />
      <path d="M24 7 L39 37 H9 Z" fill="currentColor" opacity=".14" />
      <path d="M24 7 L39 37 H9 Z" stroke="currentColor" strokeWidth="3.2" strokeLinejoin="round" />
      <path d="M17.5 25.5 L30.5 24" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" opacity=".45" />
      <path d="M31 21.5 L45 13.5" stroke="#1f5aa6" strokeWidth="3.2" strokeLinecap="round" />
      <path d="M32.5 25 L45.5 24" stroke="#f7f1e3" strokeWidth="3.2" strokeLinecap="round" />
      <path d="M31 28.5 L45 35" stroke="#8a5a12" strokeWidth="3.2" strokeLinecap="round" />
    </svg>
  );
}

export function Mark({ compact = false }: { compact?: boolean }) {
  return (
    <div className={`mark ${compact ? "mark-compact" : ""}`} aria-hidden="true">
      <PrismGlyph size={compact ? 20 : 28} />
    </div>
  );
}
