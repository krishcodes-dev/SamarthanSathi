import useStore from '../store/useStore';
import { CheckCircle, AlertCircle, Info, X, type LucideIcon } from 'lucide-react';

export default function NotificationToast() {
    const { notifications, removeNotification } = useStore();

    if (notifications.length === 0) return null;

    return (
        <div
            role="status"
            className="pointer-events-none fixed inset-x-4 top-4 z-50 flex flex-col items-end gap-3"
        >
            {notifications.map((notif) => (
                <ToastItem
                    key={notif.id}
                    notif={notif}
                    onClose={() => removeNotification(notif.id)}
                />
            ))}
        </div>
    );
}

function ToastItem({
    notif,
    onClose,
}: {
    notif: { type: string; message: string };
    onClose: () => void;
}) {
    const config: Record<
        string,
        { icon: LucideIcon; bg: string; border: string; text: string; iconColor: string }
    > = {
        success: {
            icon: CheckCircle,
            bg: 'bg-surface',
            border: 'border-l-4 border-l-success',
            text: 'text-fg',
            iconColor: 'text-success',
        },
        error: {
            icon: AlertCircle,
            bg: 'bg-surface',
            border: 'border-l-4 border-l-danger',
            text: 'text-fg',
            iconColor: 'text-danger',
        },
        info: {
            icon: Info,
            bg: 'bg-surface',
            border: 'border-l-4 border-l-info',
            text: 'text-fg',
            iconColor: 'text-info',
        },
    };

    const style = config[notif.type] || config.info;
    const Icon = style.icon;

    return (
        <div
            className={`pointer-events-auto w-full max-w-sm p-4 rounded-lg shadow-lg border border-line ${style.bg} ${style.border} flex items-start gap-3`}
        >
            <div className={`mt-0.5 ${style.iconColor}`}>
                <Icon size={20} />
            </div>
            <div className="flex-1">
                <p className={`text-sm font-medium ${style.text}`}>{notif.message}</p>
            </div>
            <button
                onClick={onClose}
                className="-m-3 p-3 text-muted hover:text-fg"
                aria-label="Close notification"
            >
                <X size={16} />
            </button>
        </div>
    );
}
