import { Component, Suspense, type ComponentProps, type ReactNode } from 'react';
import { LeafletMap } from '../utils/map';

const BOX = 'flex items-center justify-center rounded-lg border border-line text-sm text-muted';

/** Keeps a map that can't load (a tab opened before a deploy asks for a chunk that is gone) inside
 * its own box. No automatic reload: it could lose what the dispatcher has typed elsewhere. */
class MapFailure extends Component<
    { className: string; children: ReactNode },
    { failed: boolean }
> {
    state = { failed: false };

    static getDerivedStateFromError() {
        return { failed: true };
    }

    render() {
        if (!this.state.failed) return this.props.children;
        return (
            <div
                role="alert"
                className={`${BOX} flex-col gap-3 p-4 text-center ${this.props.className}`}
            >
                <p>The map couldn't load. The app may have been updated since this page opened.</p>
                <button
                    type="button"
                    onClick={() => window.location.reload()}
                    className="btn-secondary min-h-8 px-3"
                >
                    Reload the page
                </button>
            </div>
        );
    }
}

/** The lazy map with its loading box and its own failure box, both the map's size. */
export default function MapBox(props: ComponentProps<typeof LeafletMap>) {
    const className = props.className ?? '';
    return (
        <MapFailure className={className}>
            <Suspense fallback={<p className={`${BOX} ${className}`}>Loading the map…</p>}>
                <LeafletMap {...props} />
            </Suspense>
        </MapFailure>
    );
}
