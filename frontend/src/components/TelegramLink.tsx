import { Send } from 'lucide-react';

export const BOT_LINK = 'https://t.me/samarthansathi_bot';
export const BOT_NAME = '@samarthansathi_bot';

/** "Report on Telegram: @samarthansathi_bot", opening the bot. */
export default function TelegramLink({ className = '' }: { className?: string }) {
    return (
        <p className={`flex flex-wrap items-center gap-1 text-sm text-gray-700 ${className}`}>
            <Send size={14} aria-hidden="true" className="text-sky-700" />
            Report on Telegram:{' '}
            <a
                href={BOT_LINK}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-blue-700 underline"
            >
                {BOT_NAME}
            </a>
        </p>
    );
}
