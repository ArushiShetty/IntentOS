export function Logo({ compact = false, onClick }: { compact?: boolean; onClick?: () => void }) {
  return (
    <button type="button" className="brand" onClick={onClick} aria-label="IntentOS">
      <span className="brand-mark" aria-hidden="true">
        <i />
        <i />
      </span>
      {!compact && (
        <span className="brand-name">
          Intent<span>OS</span>
        </span>
      )}
    </button>
  )
}
