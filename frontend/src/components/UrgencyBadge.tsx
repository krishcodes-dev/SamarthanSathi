import { urgencyStyle } from '../utils/urgency';

// The level as a label and an icon as well as a colour, so it never relies on colour alone.
export default function UrgencyBadge({ level }: { level?: string }) {
    const config = urgencyStyle(level);
    const Icon = config.icon;
    return (
        <span className={`chip border text-sm ${config.bg} ${config.border} ${config.text}`}>
            <Icon size={14} aria-hidden="true" />
            <span className="font-semibold">{config.label}</span>
        </span>
    );
}
