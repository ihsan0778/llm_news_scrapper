import React, { useEffect, useState } from "react";

export default function TopicModal({ topic, onClose }) {
  const [summary, setSummary] = useState(null);

  useEffect(() => {
    const fetchSummary = async () => {
      try {
        const res = await fetch(`http://127.0.0.1:8000/summary/${topic.id}`);
        const data = await res.json();
        setSummary(data);
      } catch (err) {
        console.error("Failed to fetch summary", err);
        setSummary({ summary: "Failed to load summary.", citations: [] });
      }
    };
    fetchSummary();
  }, [topic]);

  return (
    <div className="fixed inset-0 bg-black/50 flex justify-center items-center z-50">
      <div className="bg-white rounded-2xl shadow-xl max-w-2xl w-full p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-3 right-3 text-gray-500 hover:text-gray-700"
        >
          ✖
        </button>
        <h2 className="text-2xl font-bold mb-4">{topic.label}</h2>

        {!summary ? (
          <p className="text-gray-500">Loading summary...</p>
        ) : (
          <>
            <p className="mb-4 text-gray-800">{summary.summary}</p>
            <h3 className="font-semibold mb-2">Sources:</h3>
            <ul className="list-disc pl-5 text-blue-600">
              {summary.citations && summary.citations.length ? (
                summary.citations.map((c, idx) => (
                  <li key={idx}>
                    <a href={c.url} target="_blank" rel="noopener noreferrer">
                      {c.title || c.url}
                    </a>
                  </li>
                ))
              ) : (
                <li className="text-gray-500">No sources available</li>
              )}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
