import { ArrowRightIcon, CheckIcon, ClockIcon, XIcon } from './Icons';

const STATUS_META = {
  ON_TIME: { label: 'On Time', Icon: CheckIcon },
  DELAYED: { label: 'Delayed', Icon: ClockIcon },
  MOVED: { label: 'Moved', Icon: ArrowRightIcon },
  CANCELED: { label: 'Canceled', Icon: XIcon },
};

// US-12, FR-20, NFR-6: status badge always combines icon, text and colour.
export default function StatusBadge({ status }) {
  const meta = STATUS_META[status] ?? { label: status, Icon: CheckIcon };
  const Icon = meta.Icon;
  return (
    <span className={`status-badge status-${status.toLowerCase()}`}>
      <Icon size={14} />
      <span>{meta.label}</span>
    </span>
  );
}
