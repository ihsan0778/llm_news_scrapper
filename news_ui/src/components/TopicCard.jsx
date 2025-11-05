import React from "react";

export default function TopicCard({ topic, onClick }) {
  return (
    <div
      onClick={onClick}
      className="cursor-pointer bg-white shadow rounded-xl p-4 hover:shadow-lg transition"
    >
      <h2 className="text-lg font-semibold mb-2">{topic.label}</h2>
      <p className="text-sm text-gray-600">
        📰 {topic.member_count} articles | ⭐ {topic.score}
      </p>
    </div>
  );
}
