// Client-side preview of the backend guardrail. The backend remains the source of truth.
const CARDHOLDER = /(card ?number|\bpan\b|cardholder|card holder|porteur|num[eé]ro (de )?carte|nom du client|track (a |the )?(customer|client|person)|suivre (le|un) (client|porteur)|raqm (el )?carte|رقم البطاقة)/i;
const OFF_TOPIC = /(weather|m[eé]t[eé]o|recipe|recette|football|politic|[eé]lection|joke|blague|horoscope|crypto price)/i;

export function checkGuardrail(question) {
  if (CARDHOLDER.test(question))
    return "I can't help with questions about individual cardholders or card numbers. SATIM Anomaly Intelligence only analyses merchant-level operational activity. Try asking about a merchant, channel or incident.";
  if (OFF_TOPIC.test(question))
    return "That's outside what I can help with here. I can answer questions about payment volumes, decline rates, incidents and merchant health.";
  return null;
}