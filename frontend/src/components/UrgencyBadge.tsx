import { urgencyStyle } from '../utils/urgency';

export default function UrgencyBadge({ level, score }: { level?: string; score?: number }) {
    const config = urgencyStyle(level);

    const Icon = config.icon;

    return (
        <div
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border ${config.bg} ${config.border} ${config.text} font-medium text-xs shadow-sm`}
        >
            <Icon size={14} className="stroke-2" />
            <span>{config.label}</span>
            {score !== undefined && (
                <span className="opacity-75 ml-0.5 border-l border-current pl-1.5 text-[10px] tracking-wide">
                    {score}
                </span>
            )}
        </div>
    );
}
