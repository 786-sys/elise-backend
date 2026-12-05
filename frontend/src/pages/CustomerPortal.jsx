import { useEffect, useRef, useState } from 'react';
import { ArrowRight, ArrowUpRight, AudioLines, Building2, CheckCircle2, ChevronDown, Clock3, Headphones, Mail, MapPin, Mic, MessageCircle, Phone, Play, Send, ShieldCheck, Sparkles, Star, Video, X } from 'lucide-react';
import Brand from '../components/Brand.jsx';
import { api, getIdentity, saveIdentity, voiceAudioUrl } from '../lib/api.js';

const fallbackProperties = [
  { id: 'sample-1', name: 'Harborline Heights', locality: 'Powai', bedrooms: 2, area: 845, monthly_rent: 48500, availability: 'available', description: 'Bright, thoughtfully planned homes close to the lake.' },
  { id: 'sample-2', name: 'Palm Grove Residences', locality: 'Chembur', bedrooms: 2, area: 790, monthly_rent: 39000, availability: 'available', description: 'A calm residential community with open green spaces.' },
  { id: 'sample-3', name: 'Skyline One', locality: 'Andheri East', bedrooms: 2, area: 815, monthly_rent: 42000, availability: 'available', description: 'Contemporary homes with convenient business-district access.' },
];

const currency = (value) => value == null ? 'Ask for price' : `₹${Number(value).toLocaleString('en-IN')}/mo`;

export default function CustomerPortal() {
  const [properties, setProperties] = useState(fallbackProperties);
  const [selectedProperty, setSelectedProperty] = useState(null);
  const organizationSlug = new URLSearchParams(window.location.search).get('org')
    || import.meta.env.VITE_ORGANIZATION_SLUG || 'elise-demo';
  const [mode, setMode] = useState('sms');
  const [dialogOpen, setDialogOpen] = useState(false);
  const [form, setForm] = useState({ name: '', phone: '', email: '', subject: 'Property enquiry', message: '' });
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(null);
  const [recording, setRecording] = useState(false);
  const [audioFile, setAudioFile] = useState(null);
  const [audioUrl, setAudioUrl] = useState('');
  const [audioId, setAudioId] = useState('');
  const mediaRecorder = useRef(null);
  const chunks = useRef([]);
  const fileInput = useRef(null);
  const conversationRef = useRef(null);

  useEffect(() => {
    api.publicProperties(organizationSlug).then((data) => {
      if (Array.isArray(data.items) && data.items.length) setProperties(data.items);
    }).catch(() => {});
    const identity = getIdentity();
    setForm((old) => ({ ...old, name: identity.name || '', phone: identity.phone || '', email: identity.email || '' }));
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
      if (mediaRecorder.current?.state === 'recording') mediaRecorder.current.stop();
    };
  }, []);

  const update = (key, value) => setForm((old) => ({ ...old, [key]: value }));

  const openConversation = (nextMode, property = null) => {
    setSelectedProperty(property);
    setMode(nextMode);
    setNotice(null);
    setDialogOpen(true);
    setAudioId('');
    setAudioFile(null);
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    setAudioUrl('');
  };

  const makePayload = (sender, text, channel, subject) => {
    const identity = getIdentity();
    const payload = {
      sender,
      display_name: form.name.trim() || undefined,
      subject: subject || undefined,
      text,
      organization_slug: import.meta.env.VITE_ORGANIZATION_SLUG || 'legacy-elise',
    };
    if (identity.customer_id) payload.customer_id = identity.customer_id;
    if (identity.conversation_id) payload.conversation_id = identity.conversation_id;
    return payload;
  };

  const rememberResponse = (result, channel, sender) => {
    saveIdentity({
      customer_id: result.customer_id,
      conversation_id: result.conversation_id,
      name: form.name.trim(),
      [channel === 'email' ? 'email' : 'phone']: sender,
    });
  };

  const submitTextChannel = async (event) => {
    event.preventDefault();
    const sender = mode === 'email' ? form.email.trim() : form.phone.trim();
    if (!sender || !form.message.trim()) {
      setNotice({ type: 'error', text: `Please enter your ${mode === 'email' ? 'email address' : 'phone number'} and message.` });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const route = mode === 'email' ? '/api/v1/channels/email/inbound' : '/api/v1/channels/sms/inbound';
      const result = await api.post(route, makePayload(sender, form.message.trim(), mode, form.subject));
      rememberResponse(result, mode, sender);
      setNotice({ type: 'success', result, channel: mode });
      setForm((old) => ({ ...old, message: '' }));
    } catch (error) {
      setNotice({ type: 'error', text: error.message });
    } finally {
      setBusy(false);
    }
  };

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunks.current = [];
      recorder.ondataavailable = (event) => { if (event.data.size) chunks.current.push(event.data); };
      recorder.onstop = () => {
        const audioType = (recorder.mimeType || 'audio/webm').split(';')[0];
        const blob = new Blob(chunks.current, { type: audioType });
        const file = new File([blob], 'elise-voice-enquiry.webm', { type: audioType });
        setAudioFile(file);
        setAudioUrl(URL.createObjectURL(blob));
        stream.getTracks().forEach((track) => track.stop());
        setRecording(false);
      };
      mediaRecorder.current = recorder;
      recorder.start();
      setRecording(true);
      setNotice({ type: 'info', text: 'Listening… speak naturally, then stop when you are done.' });
    } catch {
      setNotice({ type: 'error', text: 'Microphone access was blocked. You can upload an audio recording instead.' });
    }
  };

  const stopRecording = () => {
    if (mediaRecorder.current?.state === 'recording') mediaRecorder.current.stop();
  };

  const submitVoice = async () => {
    if (!audioFile) {
      setNotice({ type: 'error', text: 'Record a voice message or choose an audio file first.' });
      return;
    }
    if (!form.phone.trim()) {
      setNotice({ type: 'error', text: 'Enter a phone number so Elise can associate this voice enquiry with your customer profile.' });
      return;
    }
    setBusy(true);
    setNotice({ type: 'info', text: 'Transcribing your voice message…' });
    try {
      const body = new FormData();
      body.append('file', audioFile);
      const transcription = await api.upload('/api/v1/channels/voice/transcribe', body);
      if (!transcription.transcript?.trim()) throw new Error('No speech was detected. Please record your message again.');
      const result = await api.post('/api/v1/channels/voice/transcript', {
        ...makePayload(form.phone.trim(), transcription.transcript, 'voice', 'Voice property enquiry'),
      });
      rememberResponse(result, 'voice', form.phone.trim());
      setAudioId(result.voice_output?.audio_id || '');
      setNotice({ type: 'success', result, transcript: transcription.transcript, channel: 'voice' });
    } catch (error) {
      setNotice({ type: 'error', text: error.message });
    } finally {
      setBusy(false);
    }
  };

  const propertyImage = (index) => [
    'https://images.unsplash.com/photo-1600607687939-ce8a6c25118c?auto=format&fit=crop&w=900&q=85',
    'https://images.unsplash.com/photo-1600210492486-724fe5c67fb0?auto=format&fit=crop&w=900&q=85',
    'https://images.unsplash.com/photo-1600566753086-00f18fb6b3ea?auto=format&fit=crop&w=900&q=85',
  ][index % 3];

  return (
    <div className="customer-page">
      <header className="public-nav wrap-wide">
        <a className="brand-link" href="#top"><Brand /></a>
        <nav className="public-links">
          <a href="#properties">Explore homes</a>
          <a href="#how-it-works">How it works</a>
          <a href="#contact-options">Contact Elise</a>
        </nav>
        <div className="nav-actions">
          <a className="dealer-link" href="/dealer">For property teams <ArrowUpRight size={15}/></a>
          <button className="button button-dark button-small" onClick={() => openConversation('sms')}>Talk to Elise <ArrowRight size={15}/></button>
        </div>
      </header>

      <main id="top">
        <section className="customer-hero wrap-wide">
          <div className="hero-copy">
            <div className="eyebrow"><span className="pulse-dot"/> YOUR ALWAYS-ON PROPERTY CONCIERGE</div>
            <h1>Find your place.<br/><em>We'll take it from here.</em></h1>
            <p className="hero-lede">A better way to discover your next home. Ask questions, explore verified listings and arrange a viewing — with Elise, your AI property assistant.</p>
            <div className="hero-ctas">
              <button className="button button-primary" onClick={() => openConversation('sms')}>Start a conversation <ArrowRight size={17}/></button>
              <a className="text-link" href="#properties">Explore properties <ArrowUpRight size={16}/></a>
            </div>
            <div className="hero-proof"><div className="avatar-stack"><i>R</i><i>M</i><i>A</i><i>+</i></div><span>Here whenever your property search needs a hand.</span></div>
          </div>
          <div className="hero-visual">
            <div className="hero-visual-glow"/>
            <div className="hero-photo"><img src="https://images.unsplash.com/photo-1600607687920-4e2a09cf159d?auto=format&fit=crop&w=1400&q=90" alt="Sunlit contemporary living room" /></div>
            <div className="floating-note note-top"><span className="note-icon"><Sparkles size={16}/></span><span><b>Meet Elise</b><small>Your personal property guide</small></span><span className="online-pip"/></div>
            <div className="floating-note note-bottom"><div className="mini-house"><Building2 size={20}/></div><span><b>One conversation. Every channel.</b><small>Pick up right where you left off.</small></span></div>
            <div className="hero-stamp"><span>THE</span><b>ELISE</b><span>EXPERIENCE</span></div>
          </div>
        </section>

        <section className="trust-strip"><div className="wrap-wide trust-inner"><div><ShieldCheck size={17}/> Thoughtful, consistent assistance</div><div><Clock3 size={17}/> Available around the clock</div><div><MessageCircle size={17}/> One connected conversation</div></div></section>

        <section className="section-pad wrap-wide" id="contact-options">
          <div className="section-heading split-heading"><div><div className="eyebrow eyebrow-muted">CONNECT YOUR WAY</div><h2>However you reach out,<br/><em>Elise is already there.</em></h2></div><p>Choose the channel that works for you. Your enquiry is handled by the same assistant, with your preferences and conversation context kept together.</p></div>
          <div className="channel-cards">
            <button className="channel-card channel-sms" onClick={() => openConversation('sms')}><span className="channel-icon"><MessageCircle size={22}/></span><span className="channel-index">01 / TEXT</span><h3>Send a message</h3><p>Send a text enquiry with your mobile number. Elise processes it and can reply by SMS when delivery is enabled.</p><span className="card-cta">Continue with SMS <ArrowUpRight size={16}/></span></button>
            <button className="channel-card channel-voice" onClick={() => openConversation('voice')}><span className="channel-icon"><Mic size={22}/></span><span className="channel-index">02 / VOICE</span><h3>Just say hello</h3><p>Tell Elise what you are looking for. Speak naturally and listen to a spoken response.</p><span className="card-cta">Start voice enquiry <ArrowUpRight size={16}/></span></button>
            <button className="channel-card channel-email" onClick={() => openConversation('email')}><span className="channel-icon"><Mail size={22}/></span><span className="channel-index">03 / EMAIL</span><h3>Write to Elise</h3><p>Share the details at your own pace. Your email enquiry joins your ongoing conversation.</p><span className="card-cta">Compose an email <ArrowUpRight size={16}/></span></button>
          </div>
        </section>

        <section className="properties-section" id="properties"><div className="wrap-wide section-pad"><div className="section-heading split-heading"><div><div className="eyebrow eyebrow-muted">A PLACE TO BEGIN</div><h2>Homes worth<br/><em>coming home to.</em></h2></div><p>Explore a sample of properties from the connected organization. Ask Elise about details and availability before making a decision.</p></div><div className="property-grid">{properties.slice(0, 3).map((property, index) => <article className="property-card" key={property.id || index}><div className="property-image"><img src={propertyImage(index)} alt={property.name} loading="lazy"/><span className="property-tag">{property.availability || 'Enquire'}</span><button className="property-save" aria-label="Save property" onClick={() => openConversation('sms')}><Star size={16}/></button></div><div className="property-body"><div className="property-location"><MapPin size={14}/>{property.locality}</div><h3>{property.name}</h3><div className="property-facts"><span>{property.bedrooms || property.units?.[0]?.bedrooms || '—'} beds</span><span>{property.area_sqft || property.units?.[0]?.area_sqft || 'Ask'} sq.ft.</span></div><div className="property-bottom"><strong>{currency(property.monthly_rent || property.units?.find((u) => u.availability === 'available')?.monthly_rent)}</strong><button className="icon-arrow" onClick={() => openConversation('sms')} aria-label={`Ask about ${property.name}`}><ArrowUpRight size={17}/></button></div></div></article>)}</div><p className="inventory-note"><ShieldCheck size={14}/> Listings are illustrative until current availability is confirmed by the organization.</p></div></section>

        <section className="how-section wrap-wide section-pad" id="how-it-works"><div className="how-intro"><div className="eyebrow eyebrow-muted">A MORE HUMAN WAY TO AUTOMATE</div><h2>Less chasing.<br/><em>More moving forward.</em></h2><p>Elise helps you move from a first question to the next useful step — without repeating yourself every time you change channels.</p><button className="button button-outline" onClick={() => openConversation('voice')}>Meet your assistant <ArrowRight size={16}/></button></div><div className="steps-list"><div className="step-row"><span>01</span><div><h3>Tell us what matters</h3><p>Share your budget, preferred area, bedrooms and timeline in your own words.</p></div><MessageCircle size={20}/></div><div className="step-row"><span>02</span><div><h3>Get a grounded response</h3><p>Elise uses the organization's connected knowledge and property information.</p></div><Sparkles size={20}/></div><div className="step-row"><span>03</span><div><h3>Take the next step</h3><p>Ask for more details or request a viewing. The organization can follow up through its CRM.</p></div><Video size={20}/></div></div></section>
      </main>

      <footer className="public-footer"><div className="wrap-wide footer-inner"><Brand/><span>Conversations made easier, by ELISE AI.</span><a href="/dealer">Property team sign in <ArrowUpRight size={14}/></a></div></footer>

      {dialogOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) setDialogOpen(false); }}><section className="conversation-modal" role="dialog" aria-modal="true" aria-labelledby="conversation-title"><header className="modal-header"><div className="assistant-avatar"><Sparkles size={20}/></div><div><strong>Elise AI</strong><span><i className="online-pip"/> Your property concierge</span></div><button className="modal-close" onClick={() => setDialogOpen(false)} aria-label="Close"><X size={19}/></button></header><div className="modal-content"><div className="modal-intro"><div className="eyebrow eyebrow-muted">LET'S GET STARTED</div><h2 id="conversation-title">How can I help <em>today?</em></h2><p>Choose a channel. Your details and preferences can be carried across future conversations.</p></div><div className="channel-switcher"><button className={mode === 'sms' ? 'active' : ''} onClick={() => { setMode('sms'); setNotice(null); }}><MessageCircle size={16}/> SMS</button><button className={mode === 'voice' ? 'active' : ''} onClick={() => { setMode('voice'); setNotice(null); }}><Mic size={16}/> Voice</button><button className={mode === 'email' ? 'active' : ''} onClick={() => { setMode('email'); setNotice(null); }}><Mail size={16}/> Email</button></div><div className="form-grid"><label className="field full-field">Your name<input value={form.name} onChange={(e) => update('name', e.target.value)} placeholder="e.g. Alex Morgan" autoComplete="name"/></label>{mode === 'email' ? <label className="field full-field">Email address<input type="email" value={form.email} onChange={(e) => update('email', e.target.value)} placeholder="you@example.com" autoComplete="email" required/></label> : <label className="field full-field">Mobile number<input type="tel" value={form.phone} onChange={(e) => update('phone', e.target.value)} placeholder="+91 98765 43210" autoComplete="tel" required/></label>}
          {mode === 'email' && <label className="field full-field">Subject<input value={form.subject} onChange={(e) => update('subject', e.target.value)} placeholder="Property enquiry"/></label>}
          {mode === 'voice' ? <div className="voice-recorder full-field"><div className="voice-recorder-main"><div className={`voice-orb ${recording ? 'recording' : ''}`}><AudioLines size={27}/></div><div><strong>{recording ? 'Listening to you…' : audioFile ? 'Recording ready' : 'Speak to Elise'}</strong><span>{recording ? 'Tap stop when you have finished.' : audioFile ? audioFile.name : 'Record a short message or upload an audio file.'}</span></div></div><div className="voice-actions">{!recording ? <button className="button button-primary button-small" onClick={startRecording}><Mic size={15}/> Record</button> : <button className="button button-danger button-small" onClick={stopRecording}>Stop recording</button>}<button className="button button-outline button-small" onClick={() => fileInput.current?.click()}>Upload audio</button><input ref={fileInput} type="file" accept="audio/*" hidden onChange={(e) => setAudioFile(e.target.files?.[0] || null)}/></div>{audioUrl && <audio controls src={audioUrl} className="audio-control"/>}</div> : <label className="field full-field">Your message<textarea rows={4} value={form.message} onChange={(e) => update('message', e.target.value)} placeholder={mode === 'email' ? 'Tell us a little about the home you have in mind…' : 'What would you like to know about your next home?'} required/></label>}
        </div><div className="privacy-note"><ShieldCheck size={15}/> Your enquiry is securely processed by the organization using ELISE AI.</div>
        {notice && <div className={`result-panel result-${notice.type}`}><div className="result-heading">{notice.type === 'success' ? <><CheckCircle2 size={17}/> Elise has responded</> : notice.type === 'error' ? 'We could not send that yet' : notice.text}</div>{notice.type === 'success' && <><p className="result-response">{notice.result.response}</p>{notice.transcript && <p className="transcript"><b>You said:</b> {notice.transcript}</p>}{notice.result.voice_output?.audio_id && <audio controls className="audio-control" src={voiceAudioUrl(notice.result.voice_output.audio_id)}/>}{notice.result.delivery?.status === 'sent' && <small>Message sent through {notice.result.delivery.provider}.</small>}{notice.result.delivery === 'not_sent_local_demo' && <small>Demo mode: response generated. External delivery is currently disabled.</small>}</>}{notice.type === 'error' && <p>{notice.text}</p>}</div>}
        <div className="modal-submit">{mode === 'voice' ? <button className="button button-primary button-wide" onClick={submitVoice} disabled={busy || recording}>{busy ? 'Processing your voice…' : 'Send voice enquiry'} <ArrowRight size={16}/></button> : <button className="button button-primary button-wide" onClick={submitTextChannel} disabled={busy}>{busy ? 'Sending to Elise…' : mode === 'email' ? 'Send email enquiry' : 'Send SMS enquiry'} <Send size={16}/></button>}</div><p className="modal-disclaimer">By continuing, you agree that the organization may use your enquiry to respond to your property request.</p></div></section></div>}
    </div>
  );
}
