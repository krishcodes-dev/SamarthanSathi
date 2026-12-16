import { urgencyStyle } from '../utils/urgency';

// The level as a label and an icon as well as a colour, so it never relies on colour alone.
// `small`: the queue's dense rows.
export default function UrgencyBadge({
    level,
    small = false,
}: {
    level?: string;
    small?: boolean;
}) {
    const config = urgencyStyle(level);
    const Icon = config.icon;
    return (
        <span
            className={`chip shrink-0 border ${small ? '' : 'text-sm'} ${config.bg} ${config.border} ${config.text}`}
        >
            <Icon size={small ? 12 : 14} aria-hidden="true" />
            <span className="font-semibold">{config.label}</span>
        </span>
    );
}
