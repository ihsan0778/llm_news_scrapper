import React, { useEffect, useState } from "react";
import TopicCard from "./components/TopicCard";
import TopicModal from "./components/TopicModal";

export default function App() {
  const [topics, setTopics] = useState([]);
  const [loading, setLoading] = useState(false);
  const [selectedTopic, setSelectedTopic] = useState(null);

  const fetchTopics = async () => {
    setLoading(true);
    try {
      const res = await fetch("http://127.0.0.1:8000/topics");
      const data = await res.json();
      setTopics(data);
    } catch (err) {
      console.error("Failed to fetch topics", err);
    }
    setLoading(false);
  };

  useEffect(() => {
    fetchTopics();
    const id = setInterval(fetchTopics, 30_000); // refresh every 30s
    return () => clearInterval(id);
  }, []);

  return (
    <div className="min-h-screen bg-gray-100 p-6">
      <div className="max-w-5xl mx-auto">
        <h1 className="text-3xl font-bold text-center mb-6">🌐 Global News Topic Tracker</h1>
        <div className="flex justify-between items-center mb-4">
          <p className="text-gray-600">Trending topics from Google News</p>
          <button
            onClick={fetchTopics}
            className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg shadow"
          >
            Refresh
          </button>
        </div>

        {loading ? (
          <p className="text-center text-gray-500">Loading topics...</p>
        ) : topics.length === 0 ? (
          <p className="text-center text-gray-500">No topics yet — waiting for the backend to ingest articles.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {topics.map((topic) => (
              <TopicCard key={topic.id} topic={topic} onClick={() => setSelectedTopic(topic)} />
            ))}
          </div>
        )}

        {selectedTopic && <TopicModal topic={selectedTopic} onClose={() => setSelectedTopic(null)} />}
      </div>
    </div>
  );
}
