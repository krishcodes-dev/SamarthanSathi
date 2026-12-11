import { Globe, MessageCircle, Send } from 'lucide-react';
import type { Channel } from '../api/client';

const CHANNELS: Record<Channel, { label: string; Icon: typeof Globe; chip: string }> = {
    web: { label: 'Web', Icon: Globe, chip: 'bg-gray-100 text-gray-700' },
    telegram: { label: 'Telegram', Icon: Send, chip: 'bg-sky-50 text-sky-800' },
    whatsapp: { label: 'WhatsApp', Icon: MessageCircle, chip: 'bg-green-50 text-green-800' },
};

/** Where a request came in: a small chip on the cards and the request page. */
export default function ChannelBadge({ channel }: { channel: Channel }) {
    const { label, Icon, chip } = CHANNELS[channel];
    return (
        <span className={`chip ${chip}`} title={`Reported on ${label}`}>
            <Icon size={12} aria-hidden="true" />
            {label}
        </span>
    );
}
