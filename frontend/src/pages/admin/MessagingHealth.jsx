import React, { useState, useEffect } from 'react';
import { Mail, MessageSquare, RefreshCw, Send, CheckCircle2, XCircle, AlertTriangle } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';

const MessagingHealth = () => {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [testChannel, setTestChannel] = useState('SMS');
  const [testDest, setTestDest] = useState('');
  const [sendingTest, setSendingTest] = useState(false);
  const { addToast } = useToast();

  const loadHealth = async () => {
    setLoading(true);
    try {
      const res = await api.get('/auth/messaging-health/');
      setHealth(res.data);
    } catch {
      addToast('Failed to load messaging health.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHealth();
  }, []);

  const handleSendTest = async (e) => {
    e.preventDefault();
    setSendingTest(true);
    try {
      const res = await api.post('/auth/messaging-health/test/', {
        channel: testChannel,
        destination: testDest,
      });
      addToast(`Test ${testChannel} sent! ID: ${res.data.message_id || 'ok'}`, 'success');
      loadHealth();
    } catch (err) {
      addToast(err.response?.data?.error || `Test ${testChannel} failed.`, 'error');
      loadHealth();
    } finally {
      setSendingTest(false);
    }
  };

  const handleRefreshLog = async (id) => {
    try {
      const res = await api.post(`/auth/messaging-health/refresh/${id}/`);
      addToast(`Updated status: ${res.data.status}`, 'info');
      loadHealth();
    } catch {
      addToast('Could not refresh delivery status.', 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Messaging Health &amp; Diagnostics</h2>
          <p className="text-sm text-slate-500">
            Email (Resend) and SMS (Arkesel) configuration status, recent delivery attempts, and live test sender
          </p>
        </div>
        <button
          onClick={loadHealth}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-700 hover:bg-slate-50 cursor-pointer"
        >
          <RefreshCw className="w-4 h-4" />
          <span>Refresh</span>
        </button>
      </div>

      {loading && !health ? (
        <div className="h-40 bg-slate-200 rounded-2xl animate-pulse" />
      ) : (
        <>
          {(health?.alerts || []).length > 0 && (
            <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 space-y-1">
              {(health.alerts || []).map((alert, idx) => (
                <div key={idx} className="flex items-center gap-2 text-xs font-bold text-amber-900">
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                  <span>{alert}</span>
                </div>
              ))}
            </div>
          )}

          <div className="grid sm:grid-cols-2 gap-4">
            <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-sm font-bold text-slate-900">
                  <Mail className="w-4 h-4 text-indigo-600" />
                  <span>Email Provider ({health?.email_provider})</span>
                </span>
                {health?.email_configured ? (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 text-xs font-bold">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Configured
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-100 text-rose-700 text-xs font-bold">
                    <XCircle className="w-3.5 h-3.5" /> Missing Key
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500">Sender: {health?.email_from || 'Not set'}</p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-sm font-bold text-slate-900">
                  <MessageSquare className="w-4 h-4 text-emerald-600" />
                  <span>SMS Provider ({health?.sms_provider})</span>
                </span>
                {health?.sms_configured ? (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-700 text-xs font-bold">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Configured
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-100 text-rose-700 text-xs font-bold">
                    <XCircle className="w-3.5 h-3.5" /> Missing Key
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500">
                Sender ID: {health?.sms_sender_id || 'AttendX'}
                {health?.sms_balance?.sms_balance !== null && health?.sms_balance?.sms_balance !== undefined
                  ? ` • Balance: ${health.sms_balance.sms_balance} SMS (${health.sms_balance.main_balance || ''})`
                  : ''}
              </p>
            </div>
          </div>

          <div className="grid sm:grid-cols-3 gap-4">
            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <p className="text-[11px] font-bold uppercase text-slate-500">Last 24h SMS Latency</p>
              <p className="text-sm font-extrabold text-slate-900 mt-1">
                Median:{' '}
                {health?.metrics_24h?.sms_median_ms != null
                  ? `${(health.metrics_24h.sms_median_ms / 1000).toFixed(1)}s`
                  : '—'}{' '}
                • p95:{' '}
                {health?.metrics_24h?.sms_p95_ms != null
                  ? `${(health.metrics_24h.sms_p95_ms / 1000).toFixed(1)}s`
                  : '—'}
              </p>
            </div>
            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <p className="text-[11px] font-bold uppercase text-slate-500">Last 7d SMS Latency</p>
              <p className="text-sm font-extrabold text-slate-900 mt-1">
                Median:{' '}
                {health?.metrics_7d?.sms_median_ms != null
                  ? `${(health.metrics_7d.sms_median_ms / 1000).toFixed(1)}s`
                  : '—'}{' '}
                • p95:{' '}
                {health?.metrics_7d?.sms_p95_ms != null
                  ? `${(health.metrics_7d.sms_p95_ms / 1000).toFixed(1)}s`
                  : '—'}
              </p>
            </div>
            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <p className="text-[11px] font-bold uppercase text-slate-500">24h Failure Rate by Provider</p>
              <div className="mt-1 space-y-0.5 text-xs text-slate-700">
                {Object.entries(health?.metrics_24h?.failure_rate_by_provider || {}).length === 0 ? (
                  <span>No attempts in last 24h</span>
                ) : (
                  Object.entries(health?.metrics_24h?.failure_rate_by_provider || {}).map(([prov, stats]) => (
                    <div key={prov} className="font-semibold">
                      {prov}: {stats.failure_rate_pct}% ({stats.failed}/{stats.total})
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          <form
            onSubmit={handleSendTest}
            className="bg-white rounded-2xl border border-slate-200 p-5 flex flex-wrap items-end gap-3"
          >
            <div>
              <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
                Channel
              </label>
              <select
                value={testChannel}
                onChange={(e) => setTestChannel(e.target.value)}
                className="px-3 py-2 rounded-xl border border-slate-300 text-xs font-bold bg-white"
              >
                <option value="SMS">SMS (Arkesel)</option>
                <option value="EMAIL">Email (Resend)</option>
              </select>
            </div>
            <div className="flex-1 min-w-[220px]">
              <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
                Test Recipient ({testChannel === 'SMS' ? 'Ghana Phone e.g. 0592007270' : 'Email'})
              </label>
              <input
                type="text"
                required
                value={testDest}
                onChange={(e) => setTestDest(e.target.value)}
                placeholder={testChannel === 'SMS' ? '0592007270' : 'you@ucc.edu.gh'}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
              />
            </div>
            <button
              type="submit"
              disabled={sendingTest}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{sendingTest ? 'Sending...' : 'Send Test Message'}</span>
            </button>
          </form>

          <div className="bg-white rounded-2xl border border-slate-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                Last 20 Delivery Attempts
              </h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-bold uppercase text-slate-500">
                    <th className="py-3 px-4">Channel</th>
                    <th className="py-3 px-4">Recipient</th>
                    <th className="py-3 px-4">Purpose</th>
                    <th className="py-3 px-4">Message ID</th>
                    <th className="py-3 px-4">Latency</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Error</th>
                    <th className="py-3 px-4 text-right">Check</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70 text-xs">
                  {(health?.logs || []).map((log) => (
                    <tr key={log.id} className="hover:bg-slate-50">
                      <td className="py-3 px-4 font-bold">
                        {log.channel} ({log.provider})
                      </td>
                      <td className="py-3 px-4 font-mono">{log.masked_destination}</td>
                      <td className="py-3 px-4">{log.purpose}</td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-500">
                        {log.provider_message_id || '—'}
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                        {log.delivery_latency_ms != null ? `${(log.delivery_latency_ms / 1000).toFixed(1)}s` : '—'}
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                            log.status === 'DELIVERED' || log.status === 'SENT'
                              ? 'bg-emerald-100 text-emerald-700'
                              : 'bg-rose-100 text-rose-700'
                          }`}
                        >
                          {log.status}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-rose-600 max-w-xs truncate">
                        {log.error_message || '—'}
                      </td>
                      <td className="py-3 px-4 text-right">
                        {log.provider_message_id && (
                          <button
                            onClick={() => handleRefreshLog(log.id)}
                            className="p-1.5 rounded-lg text-indigo-600 hover:bg-indigo-50 cursor-pointer"
                            title="Check provider delivery status"
                          >
                            <RefreshCw className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default MessagingHealth;

