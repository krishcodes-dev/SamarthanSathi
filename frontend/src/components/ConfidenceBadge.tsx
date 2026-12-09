// How sure the extraction is: secondary information, so neutral, not a traffic light next to the
// urgency label.
export default function ConfidenceBadge({ confidence }: { confidence: number }) {
    return (
        <span className="chip bg-gray-100 text-gray-700">
            {(confidence * 100).toFixed(0)}% confident
        </span>
    );
}
