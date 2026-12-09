export default function LoadingSkeleton() {
    return (
        <div className="card animate-pulse p-5">
            <div className="mb-4 h-5 w-1/4 rounded bg-gray-200"></div>
            <div className="mb-2 h-4 w-3/4 rounded bg-gray-200"></div>
            <div className="h-4 w-1/2 rounded bg-gray-200"></div>
        </div>
    );
}
