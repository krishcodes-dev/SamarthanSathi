import React, { type ErrorInfo, type ReactNode } from 'react';

type Props = { children?: ReactNode };
type State = { hasError: boolean; error: Error | null };

class ErrorBoundary extends React.Component<Props, State> {
    constructor(props: Props) {
        super(props);
        this.state = { hasError: false, error: null };
    }

    static getDerivedStateFromError(error: Error) {
        return { hasError: true, error };
    }

    componentDidCatch(error: Error, errorInfo: ErrorInfo) {
        console.error('ErrorBoundary caught:', error, errorInfo);
    }

    render() {
        if (this.state.hasError) {
            return (
                <div role="alert" className="mx-auto max-w-lg p-6">
                    <h1 className="mb-2 text-lg font-semibold text-gray-900">
                        Something went wrong
                    </h1>
                    <p className="mb-4 text-sm text-gray-600">
                        {this.state.error?.message || 'Unknown error occurred'}
                    </p>
                    <button onClick={() => window.location.reload()} className="btn-primary">
                        Reload the page
                    </button>
                </div>
            );
        }
        return this.props.children;
    }
}

export default ErrorBoundary;
