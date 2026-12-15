import { Link } from 'react-router-dom';
import mark from '../assets/brand/mark-on-dark.svg';

/** The mark and the name, linking home. The mark is decoration: the name is the link's text. */
export default function Logo({
    className = '',
    textClassName = '',
}: {
    className?: string;
    /** e.g. to keep the name for screen readers only where space is short */
    textClassName?: string;
}) {
    return (
        <Link
            to="/"
            className={`inline-flex min-h-11 shrink-0 items-center gap-2 rounded-lg text-base font-bold text-fg ${className}`}
        >
            <img src={mark} alt="" width={24} height={31} className="h-7 w-auto" />
            <span className={textClassName}>SamarthanSathi</span>
        </Link>
    );
}
