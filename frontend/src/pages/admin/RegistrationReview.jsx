import React, { useEffect, useState } from 'react';
import { ShieldAlert, CheckCircle2, XCircle, RefreshCw, AlertTriangle } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';

const RegistrationReview = () => {
  const [students, setStudents] = useState([]);
  const [disputes, setDisputes] = useState([]);
  const [statusFilter, setStatusFilter] = useState('UNCONFIRMED');
  const [loading, setLoading] = useState(true);
  const { addToast } = useToast();

  const loadData = async (status = statusFilter) => {
    setLoading(true);
    try {
      const res = await api.get(`/auth/registration-review/?status=${status}`);
      setStudents(res.data?.students || []);
      setDisputes(res.data?.disputes || []);
    } catch {
      addToast('Failed to load registration review list.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [statusFilter]);

  const handleAction = async (studentId, action) => {
    try {
      const res = await api.post(`/auth/registration-review/${studentId}/`, { action });
      addToast(res.data?.message || 'Updated.', 'success');
      loadData();
    } catch (err) {
      addToast(err.response?.data?.error || 'Could not update registration.', 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Registration Review</h2>
          <p className="text-sm text-slate-500">
            Unconfirmed personal-email registrations, flagged face enrollments, and index disputes
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 rounded-xl border border-slate-200 bg-white text-xs font-bold"
          >
            <option value="UNCONFIRMED">Pending Review</option>
            <option value="APPROVED">Approved</option>
            <option value="REJECTED">Rejected / Revoked</option>
            <option value="ALL">All Unconfirmed</option>
          </select>
          <button
            onClick={() => loadData()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs font-bold cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {loading ? (
        <div className="h-36 bg-slate-200 rounded-2xl animate-pulse" />
      ) : (
        <>
          <div className="bg-white rounded-2xl border border-slate-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                Students ({students.length})
              </h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-bold uppercase text-slate-500">
                    <th className="py-3 px-4">Student</th>
                    <th className="py-3 px-4">Emails</th>
                    <th className="py-3 px-4">Channel &amp; Face</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70 text-xs">
                  {students.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-slate-400">
                        No registrations in this filter.
                      </td>
                    </tr>
                  ) : (
                    students.map((st) => (
                      <tr key={st.student_id} className="hover:bg-slate-50">
                        <td className="py-3 px-4">
                          <div className="font-bold text-slate-900">{st.full_name}</div>
                          <div className="font-mono text-[11px] text-slate-500">{st.index_number}</div>
                        </td>
                        <td className="py-3 px-4 space-y-0.5">
                          {st.school_email && (
                            <div>
                              School: <span className="font-mono">{st.school_email}</span>{' '}
                              {st.school_email_verified ? '✓' : '(unverified)'}
                            </div>
                          )}
                          {st.personal_email && (
                            <div>
                              Personal: <span className="font-mono">{st.personal_email}</span>{' '}
                              {st.personal_email_verified ? '✓' : '(unverified)'}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4 space-y-1">
                          <div>OTP: {st.verification_channel || '—'}</div>
                          {st.face_flagged_for_review && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 text-[10px] font-bold">
                              <AlertTriangle className="w-3 h-3" /> Face Flagged
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-bold text-[11px]">
                            {st.identity_review_status}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right space-x-2">
                          <button
                            onClick={() => handleAction(st.student_id, 'APPROVE')}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-bold cursor-pointer"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Approve</span>
                          </button>
                          <button
                            onClick={() => handleAction(st.student_id, 'REVOKE')}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-600 text-white font-bold cursor-pointer"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            <span>Revoke</span>
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200 shadow-xs overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-rose-600" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                &quot;This is my index number&quot; Disputes ({disputes.length})
              </h3>
            </div>
            <div className="divide-y divide-slate-200/70 text-xs">
              {disputes.length === 0 ? (
                <p className="p-6 text-center text-slate-400">No index ownership disputes.</p>
              ) : (
                disputes.map((d) => (
                  <div key={d.id} className="p-4 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono font-bold text-slate-900">{d.index_number}</span>{' '}
                      — {d.reporter_name || 'Student'} ({d.reporter_email || 'No email'})
                      <p className="text-slate-500 mt-0.5">{d.details}</p>
                    </div>
                    <span className="px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800 font-bold text-[11px]">
                      {d.status}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default RegistrationReview;

