import { Sparkles } from 'lucide-react';

export default function Brand({ compact = false, light = false }) {
  return (
    <div className={`brand ${compact ? 'brand-compact' : ''} ${light ? 'brand-light' : ''}`}>
      <span className="brand-mark"><Sparkles size={18} strokeWidth={2.2} /></span>
      <span className="brand-word">ELISE<span>AI</span></span>
    </div>
  );
}
