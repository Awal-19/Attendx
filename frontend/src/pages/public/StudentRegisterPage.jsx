import React, { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  QrCode,
  GraduationCap,
  ArrowRight,
  User,
  Hash,
  Mail,
  Lock,
  Eye,
  EyeOff,
  Building2,
  BookOpen,
  Layers,
  Phone,
  ShieldCheck,
  ArrowLeft,
  RefreshCw,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import api from '../../services/api';
import SearchableCombobox from '../../components/common/SearchableCombobox';

const ACADEMICS_CACHE_KEY = 'attendx_reg_programmes_v2';

const maskEmailClient = (email) => {
  const val = (email || '').trim().toLowerCase();
  if (!val || !val.includes('@')) return '';
  const [local, domain] = val.split('@', 2);
  const prefix = local.length >= 2 ? local.slice(0, 2) : local.slice(0, 1);
  return `${prefix}***@${domain}`;
};

const maskPhoneClient = (phone) => {
  const digits = (phone || '').replace(/\D/g, '');
  if (digits.length < 4) return '';
  return `${'*'.repeat(Math.max(4, digits.length - 4))}${digits.slice(-4)}`;
};

const StudentRegisterPage = () => {
  const { register, verifyRegistrationOtp } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();

  const [programmes, setProgrammes] = useState([]);
  const [academicsLoading, setAcademicsLoading] = useState(true);
  const [academicsError, setAcademicsError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [otpStep, setOtpStep] = useState(null);
  const [otpCode, setOtpCode] = useState('');
  const [verifyingOtp, setVerifyingOtp] = useState(false);
  const [resendingOtp, setResendingOtp] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [smsDelayFallback, setSmsDelayFallback] = useState(false);
  const [editingDest, setEditingDest] = useState(false);
  const [destInput, setDestInput] = useState('');
  const [alreadyRegistered, setAlreadyRegistered] = useState(false);
  const [regErrorMsg, setRegErrorMsg] = useState('');
  const [reportingDispute, setReportingDispute] = useState(false);
  const [disputeSent, setDisputeSent] = useState(false);
  const [showAccessRequest, setShowAccessRequest] = useState(false);
  const [accessReason, setAccessReason] = useState('');
  const [submittingAccess, setSubmittingAccess] = useState(false);

  const [formData, setFormData] = useState({
    full_name: '',
    index_number: '',
    school_email: '',
    personal_email: '',
    password: '',
    department_id: '',
    department_name: '',
    programme_id: '',
    programme_name: '',
    academic_level: '300',
    phone_number: '',
    preferred_channel: 'AUTO',
  });

  useEffect(() => {
    if (resendCooldown <= 0) return undefined;
    const t = setTimeout(() => setResendCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearTimeout(t);
  }, [resendCooldown]);

  useEffect(() => {
    if (!otpStep?.delivery_ok || otpStep?.delivery_channel !== 'PHONE' || !otpStep?.delivery_log_id) {
      return undefined;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await api.get(`/auth/register/otp-status/${otpStep.delivery_log_id}/`);
        if (res.data?.suggest_email_fallback || res.data?.status !== 'DELIVERED') {
          setSmsDelayFallback(true);
        }
      } catch {
        setSmsDelayFallback(true);
      }
    }, 45000);
    return () => clearTimeout(timer);
  }, [otpStep]);

  const loadAcademics = async (forceRefresh = false) => {
    setAcademicsLoading(true);
    setAcademicsError('');
    try {
      if (!forceRefresh) {
        const cached = sessionStorage.getItem(ACADEMICS_CACHE_KEY);
        if (cached) {
          const parsed = JSON.parse(cached);
          if (Array.isArray(parsed.programmes)) {
            setProgrammes(parsed.programmes);
            setAcademicsLoading(false);
            return;
          }
        }
      }
      const progRes = await api.get('/academics/programmes/');
      setProgrammes(progRes.data);
      sessionStorage.setItem(
        ACADEMICS_CACHE_KEY,
        JSON.stringify({ programmes: progRes.data })
      );
    } catch {
      setAcademicsError('Could not load UCC programmes. Please retry.');
    } finally {
      setAcademicsLoading(false);
    }
  };

  useEffect(() => {
    loadAcademics();
  }, []);

  const selectedProgramme = programmes.find(
    (p) => String(p.id) === String(formData.programme_id)
  );

  const levelOptions = (() => {
    if (!selectedProgramme) return ['100', '200', '300', '400', '500', '600'];
    const durStr = `${selectedProgramme.duration || ''} ${selectedProgramme.duration_years || ''}`;
    if (durStr.includes('6')) return ['100', '200', '300', '400', '500', '600'];
    if (durStr.includes('5')) return ['100', '200', '300', '400', '500'];
    if (durStr.includes('4')) return ['100', '200', '300', '400'];
    return ['100', '200', '300', '400', '500', '600'];
  })();

  const handleProgrammeChange = (progId, progObj) => {
    if (!progObj) {
      setFormData((prev) => ({
        ...prev,
        programme_id: '',
        department_id: '',
        department_name: '',
      }));
      return;
    }
    setFormData((prev) => ({
      ...prev,
      programme_id: progId,
      department_id: progObj.department || '',
      department_name: progObj.department_name || '',
    }));
  };

  const resolvedPreferredChannel = (() => {
    const hasSchool = Boolean(formData.school_email.trim());
    const hasPersonal = Boolean(formData.personal_email.trim());
    const hasPhone = Boolean(maskPhoneClient(formData.phone_number));
    if (formData.preferred_channel === 'PHONE' && hasPhone) return 'PHONE';
    if (formData.preferred_channel === 'PERSONAL_EMAIL' && hasPersonal) return 'PERSONAL_EMAIL';
    if (formData.preferred_channel === 'SCHOOL_EMAIL' && hasSchool) return 'SCHOOL_EMAIL';
    if (hasSchool) return 'SCHOOL_EMAIL';
    if (hasPersonal) return 'PERSONAL_EMAIL';
    return 'AUTO';
  })();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setAlreadyRegistered(false);
    setRegErrorMsg('');
    setDisputeSent(false);
    try {
      const result = await register({
        ...formData,
        preferred_channel: resolvedPreferredChannel,
        role: 'STUDENT',
      });
      if (result?.requires_otp) {
        setOtpStep({
          index_number: result.index_number,
          delivery_ok: result.delivery_ok !== false,
          delivery_channel: result.delivery_channel || 'EMAIL',
          selected_option: result.selected_option || resolvedPreferredChannel,
          delivery_log_id: result.delivery_log_id || '',
          destination: result.destination || '',
          destinations: result.destinations || {},
          fallback_channel: result.fallback_channel || null,
          error_message: result.delivery_ok === false ? result.message : '',
        });
        setSmsDelayFallback(false);
        setResendCooldown(result.cooldown_seconds || 0);
        addToast(
          result.message,
          result.delivery_ok === false ? 'error' : 'info',
          result.delivery_ok === false ? 'Delivery Failed' : 'Verification Code Sent'
        );
        return;
      }
      const isVerified = result?.student_profile?.verification_status === 'VERIFIED';
      addToast(
        isVerified
          ? 'Your UCC Student account has been verified against university records!'
          : 'Account created! Your academic details are pending institutional verification.',
        'success',
        isVerified ? 'Verified Registration' : 'Registration Submitted'
      );
      navigate('/student/dashboard');
    } catch (err) {
      const data = err.response?.data;
      if (data?.already_registered) {
        setAlreadyRegistered(true);
      }
      const firstErr =
        (Array.isArray(data?.error) ? data.error[0] : data?.error) ||
        data?.school_email?.[0] ||
        data?.personal_email?.[0] ||
        data?.email?.[0] ||
        data?.index_number?.[0] ||
        data?.password?.[0] ||
        data?.non_field_errors?.[0] ||
        'Registration failed. Please verify all fields.';
      setRegErrorMsg(firstErr);
      addToast(firstErr, 'error', 'Registration Error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleReportIndexDispute = async () => {
    if (!formData.index_number.trim()) return;
    setReportingDispute(true);
    try {
      const res = await api.post('/auth/index-dispute/', {
        index_number: formData.index_number.trim(),
        full_name: formData.full_name.trim(),
        email: (formData.school_email || formData.personal_email).trim(),
      });
      setDisputeSent(true);
      addToast(res.data.message, 'success', 'Report Sent');
    } catch (err) {
      addToast(err.response?.data?.error || 'Could not submit dispute report.', 'error');
    } finally {
      setReportingDispute(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    if (!otpStep || !otpCode.trim()) return;
    setVerifyingOtp(true);
    try {
      const res = await verifyRegistrationOtp(otpStep.index_number, otpCode.trim());
      if (res?.pending_identity_review) {
        addToast(res.message, 'info', 'Pending Admin Confirmation');
        navigate('/login');
        return;
      }
      addToast('Your UCC Student account is now verified and active!', 'success', 'Account Activated');
      navigate('/student/dashboard');
    } catch (err) {
      addToast(err.response?.data?.error || 'Invalid or expired verification code.', 'error', 'Verification Failed');
    } finally {
      setVerifyingOtp(false);
    }
  };

  const handleResendOtp = async (overrideChannel = null, updatedDest = null) => {
    if (!otpStep) return;
    const targetChannel = overrideChannel || otpStep.delivery_channel || 'EMAIL';
    setResendingOtp(true);
    try {
      const payload = {
        index_number: otpStep.index_number,
        channel: targetChannel,
      };
      if (updatedDest) {
        if (targetChannel === 'PHONE') payload.phone_number = updatedDest;
        else payload.email = updatedDest;
      }
      const res = await api.post('/auth/register/resend-otp/', payload);
      setOtpStep((prev) => ({
        ...prev,
        delivery_ok: true,
        delivery_channel: res.data.delivery_channel,
        delivery_log_id: res.data.delivery_log_id || '',
        destination: res.data.destination,
        destinations: res.data.destinations || prev.destinations,
        fallback_channel: null,
        error_message: '',
      }));
      setSmsDelayFallback(false);
      setResendCooldown(res.data.cooldown_seconds || 60);
      setEditingDest(false);
      setDestInput('');
      addToast(res.data.message, 'info', 'Code Sent');
    } catch (err) {
      const data = err.response?.data;
      if (data?.delivery_ok === false) {
        setOtpStep((prev) => ({
          ...prev,
          delivery_ok: false,
          delivery_channel: data.delivery_channel || targetChannel,
          destinations: data.destinations || prev.destinations,
          fallback_channel: data.fallback_channel || null,
          error_message: data.error,
        }));
      }
      addToast(data?.error || 'Could not send code right now.', 'error');
    } finally {
      setResendingOtp(false);
    }
  };

  const handleAccessRequest = async (e) => {
    e.preventDefault();
    setSubmittingAccess(true);
    try {
      const res = await api.post('/students/access-requests/', {
        index_number: formData.index_number,
        full_name: formData.full_name,
        institutional_email: formData.email,
        phone_number: formData.phone_number,
        department_id: formData.department_id,
        programme_id: formData.programme_id,
        academic_level: formData.academic_level,
        reason: accessReason,
      });
      addToast(res.data.message, 'success', 'Access Request Submitted');
      setShowAccessRequest(false);
      setAccessReason('');
    } catch (err) {
      addToast(err.response?.data?.error || 'Could not submit access request.', 'error');
    } finally {
      setSubmittingAccess(false);
    }
  };

  return (
    <div className="relative min-h-screen w-full flex flex-col justify-center py-10 px-4 sm:px-6 lg:px-8 overflow-x-hidden selection:bg-blue-600 selection:text-white">
      <style>{`
        @keyframes regCardFloatIn {
          0% {
            opacity: 0;
            transform: translateY(18px) scale(0.985);
          }
          100% {
            opacity: 1;
            transform: translateY(0) scale(1);
          }
        }
        @keyframes regAmbientPulse {
          0%, 100% {
            opacity: 0.55;
            transform: scale(1);
          }
          50% {
            opacity: 0.8;
            transform: scale(1.06);
          }
        }
        .ucc-reg-glass-card {
          animation: regCardFloatIn 0.65s cubic-bezier(0.16, 1, 0.3, 1) forwards;
          background: linear-gradient(
            145deg,
            rgba(255, 255, 255, 0.13) 0%,
            rgba(15, 34, 78, 0.36) 45%,
            rgba(7, 17, 42, 0.44) 85%,
            rgba(185, 28, 28, 0.12) 100%
          );
          backdrop-filter: blur(25px) saturate(175%);
          -webkit-backdrop-filter: blur(25px) saturate(175%);
          border: 1px solid rgba(255, 255, 255, 0.24);
          box-shadow:
            0 30px 70px -15px rgba(2, 6, 23, 0.72),
            0 0 38px -10px rgba(37, 99, 235, 0.28),
            0 0 28px -12px rgba(220, 38, 38, 0.18),
            inset 0 1px 0 0 rgba(255, 255, 255, 0.34),
            inset 0 -1px 0 0 rgba(255, 255, 255, 0.08);
        }
        .ucc-reg-input {
          background: linear-gradient(
            135deg,
            rgba(255, 255, 255, 0.09) 0%,
            rgba(6, 16, 40, 0.44) 100%
          );
          backdrop-filter: blur(14px);
          -webkit-backdrop-filter: blur(14px);
          border: 1px solid rgba(255, 255, 255, 0.2);
          box-shadow:
            inset 0 1px 0 0 rgba(255, 255, 255, 0.12),
            0 4px 14px -4px rgba(2, 6, 23, 0.35);
          transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
        }
        .ucc-reg-input:hover {
          border-color: rgba(255, 255, 255, 0.32);
          background: linear-gradient(
            135deg,
            rgba(255, 255, 255, 0.13) 0%,
            rgba(10, 24, 58, 0.5) 100%
          );
        }
        .ucc-reg-input:focus {
          outline: none;
          border-color: rgba(96, 165, 250, 0.75);
          background: linear-gradient(
            135deg,
            rgba(255, 255, 255, 0.15) 0%,
            rgba(12, 28, 68, 0.56) 100%
          );
          box-shadow:
            0 0 0 3px rgba(37, 99, 235, 0.28),
            0 0 18px -2px rgba(220, 38, 38, 0.22),
            inset 0 1px 0 0 rgba(255, 255, 255, 0.24);
        }
        .ucc-reg-input option {
          background-color: #071430;
          color: #ffffff;
        }
        .ucc-reg-btn-primary {
          background: linear-gradient(135deg, #1d4ed8 0%, #2563eb 54%, #b91c1c 92%, #dc2626 100%);
          border: 1px solid rgba(255, 255, 255, 0.3);
          box-shadow:
            0 16px 36px -8px rgba(37, 99, 235, 0.55),
            0 8px 24px -6px rgba(220, 38, 38, 0.38),
            inset 0 1px 0 0 rgba(255, 255, 255, 0.38);
          transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
        }
        .ucc-reg-btn-primary:hover:not(:disabled) {
          transform: translateY(-2px);
          background: linear-gradient(135deg, #2563eb 0%, #3b82f6 50%, #dc2626 90%, #ef4444 100%);
          box-shadow:
            0 20px 44px -8px rgba(37, 99, 235, 0.7),
            0 12px 28px -6px rgba(220, 38, 38, 0.52),
            inset 0 1px 0 0 rgba(255, 255, 255, 0.5);
        }
        .ucc-reg-btn-primary:active:not(:disabled) {
          transform: translateY(0);
        }
      `}</style>

      {/* Authentic Full-Screen UCC Entrance Photograph & Ambient Lighting */}
      <div className="fixed inset-0 z-0 pointer-events-none">
        <img
          src="/images/ucc-authentic-entrance.jpg"
          alt="University of Cape Coast Main Entrance"
          className="w-full h-full object-cover object-center scale-[1.01]"
        />
        <div
          className="absolute inset-0"
          style={{
            background:
              'linear-gradient(135deg, rgba(4, 13, 33, 0.62) 0%, rgba(7, 20, 48, 0.46) 50%, rgba(4, 13, 33, 0.68) 100%)',
          }}
        />
        <div
          className="absolute -top-24 -left-24 w-[32rem] h-[32rem] rounded-full"
          style={{
            background: 'radial-gradient(circle, rgba(37, 99, 235, 0.32) 0%, transparent 70%)',
            filter: 'blur(55px)',
            animation: 'regAmbientPulse 9s ease-in-out infinite',
          }}
        />
        <div
          className="absolute -bottom-24 -right-20 w-[30rem] h-[30rem] rounded-full"
          style={{
            background: 'radial-gradient(circle, rgba(220, 38, 38, 0.24) 0%, transparent 70%)',
            filter: 'blur(60px)',
            animation: 'regAmbientPulse 11s ease-in-out infinite reverse',
          }}
        />
      </div>

      {/* Main Content Wrapper */}
      <div className="relative z-10 sm:mx-auto sm:w-full sm:max-w-2xl">
        {/* Header */}
        <div className="text-center mb-6">
          <Link
            to="/"
            className="group inline-flex items-center gap-3.5 px-4 py-2 rounded-2xl transition-all duration-300 hover:scale-[1.02]"
            style={{
              background: 'rgba(10, 24, 56, 0.42)',
              backdropFilter: 'blur(20px)',
              WebkitBackdropFilter: 'blur(20px)',
              border: '1px solid rgba(255, 255, 255, 0.22)',
              boxShadow:
                '0 12px 28px -8px rgba(2, 6, 23, 0.5), inset 0 1px 0 0 rgba(255, 255, 255, 0.28)',
            }}
          >
            <div className="w-10 h-10 rounded-xl bg-white/95 p-1 flex items-center justify-center shadow-md border border-white/60">
              <img
                src="/images/ucc-official-crest.png"
                alt="University of Cape Coast Crest"
                className="w-full h-full object-contain"
              />
            </div>

            <div
              className="w-9 h-9 rounded-xl flex items-center justify-center text-white shadow-md relative overflow-hidden"
              style={{
                background: 'linear-gradient(135deg, #1d4ed8 0%, #2563eb 60%, #dc2626 100%)',
                border: '1px solid rgba(255, 255, 255, 0.35)',
              }}
            >
              <QrCode className="w-4 h-4 text-white" />
            </div>

            <div className="text-left pr-1">
              <span className="block font-extrabold text-xl tracking-tight text-white leading-none">
                AttendX <span className="text-red-400">•</span>{' '}
                <span className="text-blue-200">UCC</span>
              </span>
              <span className="block text-[10px] font-bold uppercase tracking-[0.18em] text-blue-200/85 mt-0.5">
                University of Cape Coast
              </span>
            </div>
          </Link>

          <div className="mt-5 flex flex-col items-center">
            <div
              className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full mb-2.5"
              style={{
                background:
                  'linear-gradient(90deg, rgba(29, 78, 216, 0.38) 0%, rgba(15, 23, 42, 0.45) 50%, rgba(220, 38, 38, 0.32) 100%)',
                backdropFilter: 'blur(16px)',
                WebkitBackdropFilter: 'blur(16px)',
                border: '1px solid rgba(255, 255, 255, 0.22)',
              }}
            >
              <GraduationCap className="w-4 h-4 text-blue-300" />
              <span className="text-[11px] font-bold uppercase tracking-[0.16em] text-white/95">
                Official Student Onboarding Portal
              </span>
              <span className="w-1.5 h-1.5 rounded-full bg-red-400 animate-pulse" />
            </div>

            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-white drop-shadow-[0_2px_12px_rgba(2,6,23,0.6)]">
              Student Account{' '}
              <span
                style={{
                  background: 'linear-gradient(90deg, #ffffff 0%, #93c5fd 55%, #f87171 100%)',
                  WebkitBackgroundClip: 'text',
                  WebkitTextFillColor: 'transparent',
                }}
              >
                Registration
              </span>
            </h1>

            <p className="mt-1.5 text-xs sm:text-sm text-blue-100/90 max-w-md font-medium drop-shadow">
              Register with your University of Cape Coast Index Number and Institutional Email.
            </p>
          </div>
        </div>

        {/* Liquid Glass Registration Form Card */}
        <div className="ucc-reg-glass-card relative rounded-3xl py-7 px-5 sm:px-9 sm:py-8 overflow-hidden">
          <div
            className="absolute top-0 inset-x-0 h-[2px]"
            style={{
              background:
                'linear-gradient(90deg, transparent 5%, rgba(59, 130, 246, 0.85) 28%, rgba(255, 255, 255, 0.95) 50%, rgba(239, 68, 68, 0.85) 72%, transparent 95%)',
            }}
          />

          <form onSubmit={handleSubmit} className="relative z-10 space-y-4">
            {/* Row 1: Full Name & Student Index Number */}
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
                  <span>Full Name</span>
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    required
                    value={formData.full_name}
                    onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                    placeholder="Awal Sarpong"
                    className="ucc-reg-input w-full pl-10 pr-3.5 py-2.5 rounded-xl text-white placeholder-blue-100/45 text-sm font-medium"
                  />
                </div>
              </div>

              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-red-400" />
                  <span>Student Index Number</span>
                </label>
                <div className="relative">
                  <Hash className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    required
                    value={formData.index_number}
                    onChange={(e) =>
                      setFormData({ ...formData, index_number: e.target.value.toUpperCase() })
                    }
                    placeholder="PS/CSC/24/0044"
                    className="ucc-reg-input w-full pl-10 pr-3.5 py-2.5 rounded-xl text-white placeholder-blue-100/45 font-mono text-sm font-semibold tracking-wide"
                  />
                </div>
              </div>
            </div>

            {/* Row 2: Dual Email Fields (School Email + Personal Email) & Password */}
            <div className="space-y-4">
              <div className="grid sm:grid-cols-2 gap-4">
                <div>
                  <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                    <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
                    <span>School Email (@stu.ucc.edu.gh)</span>
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      type="email"
                      value={formData.school_email}
                      onChange={(e) => setFormData({ ...formData, school_email: e.target.value })}
                      placeholder="student@stu.ucc.edu.gh"
                      className="ucc-reg-input w-full pl-10 pr-3.5 py-2.5 rounded-xl text-white placeholder-blue-100/45 text-sm font-medium"
                    />
                  </div>
                </div>

                <div>
                  <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                    <span className="w-1.5 h-1.5 rounded-full bg-white/70" />
                    <span>Personal Email (Gmail, Yahoo, etc.)</span>
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      type="email"
                      value={formData.personal_email}
                      onChange={(e) => setFormData({ ...formData, personal_email: e.target.value })}
                      placeholder="you@gmail.com"
                      className="ucc-reg-input w-full pl-10 pr-3.5 py-2.5 rounded-xl text-white placeholder-blue-100/45 text-sm font-medium"
                    />
                  </div>
                </div>
              </div>
              <p className="text-[11px] text-blue-200/80 -mt-2">
                At least one email is required (school email, personal email, or both).
              </p>

              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-red-400" />
                  <span>Password (Min 8 chars)</span>
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={8}
                    value={formData.password}
                    onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                    placeholder="••••••••••••"
                    className="ucc-reg-input w-full pl-10 pr-10 py-2.5 rounded-xl text-white placeholder-blue-100/45 text-sm font-medium"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-blue-200/75 hover:text-white transition-colors cursor-pointer"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            </div>

            {/* Row 3: Searchable Programme & Auto-filled Locked Department */}
            {academicsError && (
              <div className="p-3 rounded-xl bg-rose-500/20 border border-rose-400/40 text-xs text-rose-100 flex items-center justify-between gap-2">
                <span>{academicsError}</span>
                <button
                  type="button"
                  onClick={() => loadAcademics(true)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/15 hover:bg-white/25 font-bold cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Retry</span>
                </button>
              </div>
            )}

            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-red-400" />
                  <span>Programme</span>
                </label>
                <SearchableCombobox
                  label="Programme"
                  placeholder={academicsLoading ? 'Loading programmes...' : 'Search programme, award, or school (e.g. Procurement, School of Business)...'}
                  disabled={academicsLoading}
                  options={programmes}
                  value={formData.programme_id}
                  onChange={(val, item) => handleProgrammeChange(val, item)}
                  getOptionValue={(p) => p.id}
                  getOptionLabel={(p) => p.name}
                  getOptionSubtitle={(p) =>
                    [p.award || p.degree_type, p.department_name || 'Department not assigned yet', p.school_faculty_name]
                      .filter(Boolean)
                      .join(' • ')
                  }
                  getSearchFields={(p) => [
                    p.name,
                    p.award,
                    p.award_code,
                    p.title,
                    p.department_name,
                    p.school_faculty_name,
                    p.college_name,
                  ]}
                  icon={BookOpen}
                  emptyText="No matching programme found"
                  inputClassName="ucc-reg-input text-white placeholder-blue-100/45"
                />
              </div>

              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <Lock className="w-3 h-3 text-blue-300" />
                  <span>Department (Auto-filled)</span>
                </label>
                <div className="relative">
                  <Building2 className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    readOnly
                    disabled
                    aria-label="Department (auto-filled from programme)"
                    value={
                      selectedProgramme
                        ? selectedProgramme.department_name || 'Department not assigned yet'
                        : 'Select a programme to auto-fill department'
                    }
                    className="ucc-reg-input w-full min-h-[44px] pl-10 pr-9 py-2.5 rounded-xl text-blue-100/90 text-sm font-medium opacity-85 cursor-not-allowed"
                  />
                  <Lock className="w-3.5 h-3.5 text-blue-200/70 absolute right-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
              </div>
            </div>

            {/* Row 4: Academic Level & Phone Number (Optional) */}
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
                  <span>Academic Level</span>
                </label>
                <div className="relative">
                  <Layers className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <select
                    value={levelOptions.includes(formData.academic_level) ? formData.academic_level : levelOptions[0]}
                    onChange={(e) => setFormData({ ...formData, academic_level: e.target.value })}
                    className="ucc-reg-input w-full pl-10 pr-3.5 py-2.5 rounded-xl text-white text-sm font-medium"
                  >
                    {levelOptions.map((lvl) => (
                      <option key={lvl} value={lvl}>
                        Level {lvl}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-white/95 mb-1.5">
                  <span className="w-1.5 h-1.5 rounded-full bg-white/70" />
                  <span>Phone Number (Optional)</span>
                </label>
                <div className="relative">
                  <Phone className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={formData.phone_number}
                    onChange={(e) => setFormData({ ...formData, phone_number: e.target.value })}
                    placeholder="+233 54 000 0000"
                    className="ucc-reg-input w-full pl-10 pr-3.5 py-2.5 rounded-xl text-white placeholder-blue-100/45 text-sm font-medium"
                  />
                </div>
              </div>
            </div>

            {/* Preferred Verification Channel (dynamic masked options) */}
            <div
              className="p-3.5 rounded-xl space-y-2 text-xs text-blue-100/95"
              style={{
                background: 'rgba(15, 34, 78, 0.42)',
                border: '1px solid rgba(147, 197, 253, 0.22)',
              }}
            >
              <p className="font-semibold text-white/95">Send my verification code to:</p>
              <div className="flex flex-wrap gap-x-5 gap-y-2">
                {formData.school_email.trim() && (
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="preferred_channel"
                      value="SCHOOL_EMAIL"
                      checked={resolvedPreferredChannel === 'SCHOOL_EMAIL'}
                      onChange={() => setFormData({ ...formData, preferred_channel: 'SCHOOL_EMAIL' })}
                      className="accent-blue-500"
                    />
                    <span>School email {maskEmailClient(formData.school_email)}</span>
                  </label>
                )}
                {formData.personal_email.trim() && (
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="preferred_channel"
                      value="PERSONAL_EMAIL"
                      checked={resolvedPreferredChannel === 'PERSONAL_EMAIL'}
                      onChange={() => setFormData({ ...formData, preferred_channel: 'PERSONAL_EMAIL' })}
                      className="accent-blue-500"
                    />
                    <span>Personal email {maskEmailClient(formData.personal_email)}</span>
                  </label>
                )}
                {maskPhoneClient(formData.phone_number) && (
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="radio"
                      name="preferred_channel"
                      value="PHONE"
                      checked={resolvedPreferredChannel === 'PHONE'}
                      onChange={() => setFormData({ ...formData, preferred_channel: 'PHONE' })}
                      className="accent-blue-500"
                    />
                    <span>Phone (SMS) {maskPhoneClient(formData.phone_number)}</span>
                  </label>
                )}
                {!formData.school_email.trim() && !formData.personal_email.trim() && !maskPhoneClient(formData.phone_number) && (
                  <span className="text-blue-200/75">Enter your school or personal email above to choose.</span>
                )}
              </div>
            </div>

            {/* Institutional Verification Notice */}
            <div
              className="p-3 rounded-xl flex items-start gap-2.5 text-[11px] text-blue-100/90"
              style={{
                background: 'rgba(15, 34, 78, 0.42)',
                border: '1px solid rgba(147, 197, 253, 0.22)',
              }}
            >
              <ShieldCheck className="w-4 h-4 text-blue-300 shrink-0 mt-0.5" />
              <span>
                Your details are checked against the class list where available. Department,
                Programme and Level can&apos;t be changed by you after registration; contact the
                department to correct them.
              </span>
            </div>

            {/* Submit Button */}
            <div className="pt-1">
              <button
                type="submit"
                disabled={submitting}
                className="ucc-reg-btn-primary w-full flex items-center justify-center gap-2 py-3.5 px-5 rounded-xl disabled:opacity-60 text-white font-bold text-sm tracking-wide cursor-pointer"
              >
                <span>
                  {submitting ? 'Verifying Class List...' : 'Complete Student Registration'}
                </span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>

            {regErrorMsg && (
              <div className="p-3.5 rounded-xl bg-rose-500/20 border border-rose-300/40 text-xs text-rose-100 space-y-2">
                <p className="font-semibold">{regErrorMsg}</p>
                {formData.index_number.trim() && !disputeSent && (
                  <button
                    type="button"
                    disabled={reportingDispute}
                    onClick={handleReportIndexDispute}
                    className="px-3 py-1.5 rounded-lg bg-white/15 hover:bg-white/25 text-white font-bold cursor-pointer"
                  >
                    {reportingDispute ? 'Submitting Report...' : 'This is my index number'}
                  </button>
                )}
                {disputeSent && (
                  <p className="text-emerald-200 font-semibold">Report submitted to administrators.</p>
                )}
              </div>
            )}

            {alreadyRegistered && (
              <div className="p-3.5 rounded-xl bg-amber-500/15 border border-amber-300/35 text-xs text-amber-100 flex flex-wrap items-center justify-between gap-2">
                <span>An account already exists for this index number.</span>
                <div className="flex items-center gap-3 font-bold">
                  <Link to="/login" className="underline text-white">Sign In</Link>
                  <Link to="/forgot-password" className="underline text-blue-200">Reset Password</Link>
                </div>
              </div>
            )}

            <div className="text-center pt-1">
              <button
                type="button"
                onClick={() => setShowAccessRequest((v) => !v)}
                className="text-xs font-semibold text-blue-200 hover:text-white underline underline-offset-4 cursor-pointer"
              >
                Not on the class list yet? Request Access from your Lecturer
              </button>
            </div>
          </form>

          {otpStep && (
            <form onSubmit={handleVerifyOtp} className="relative z-10 mt-6 p-5 rounded-2xl bg-blue-950/60 border border-blue-300/30 space-y-4">
              <div>
                <h3 className="text-base font-extrabold text-white">Enter 6-Digit Verification Code</h3>
                {otpStep.delivery_ok ? (
                  <p className="text-xs text-blue-100/85 mt-1">
                    Sent via <span className="font-bold text-white">{otpStep.delivery_channel === 'PHONE' ? 'Phone (SMS)' : 'Email'}</span> to{' '}
                    <span className="font-bold text-white">{otpStep.destination}</span>. Expires in 10 minutes.
                  </p>
                ) : (
                  <div className="mt-2 p-3 rounded-xl bg-rose-500/20 border border-rose-400/40 text-xs text-rose-100 space-y-2">
                    <p className="font-semibold">{otpStep.error_message}</p>
                    {otpStep.fallback_channel && (
                      <button
                        type="button"
                        disabled={resendingOtp}
                        onClick={() => handleResendOtp(otpStep.fallback_channel)}
                        className="px-3 py-1.5 rounded-lg bg-white/15 hover:bg-white/25 text-white font-bold cursor-pointer"
                      >
                        Try {otpStep.fallback_channel === 'EMAIL' ? 'Email' : 'Phone (SMS)'} instead
                      </button>
                    )}
                  </div>
                )}

                {smsDelayFallback && otpStep.delivery_channel === 'PHONE' && otpStep.destinations?.email && (
                  <div className="mt-2 p-3 rounded-xl bg-amber-500/20 border border-amber-300/40 text-xs text-amber-100 flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">Didn&apos;t get the SMS? Send it by email instead.</span>
                    <button
                      type="button"
                      disabled={resendingOtp}
                      onClick={() => handleResendOtp('EMAIL')}
                      className="px-3 py-1.5 rounded-lg bg-amber-400 text-slate-950 font-bold hover:bg-amber-300 cursor-pointer"
                    >
                      Send by Email ({otpStep.destinations.email})
                    </button>
                  </div>
                )}
              </div>

              <div className="p-3 rounded-xl bg-white/5 border border-white/10 space-y-2 text-xs text-blue-100">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-white">Send my code to:</span>
                  <div className="flex flex-wrap items-center gap-4">
                    {otpStep.destinations?.school_email && (
                      <label className="inline-flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="otpChannel"
                          checked={otpStep.selected_option === 'SCHOOL_EMAIL' || (otpStep.delivery_channel === 'EMAIL' && !otpStep.selected_option)}
                          onChange={() => handleResendOtp('SCHOOL_EMAIL')}
                          disabled={resendingOtp || resendCooldown > 0}
                          className="accent-blue-400"
                        />
                        <span>School email ({otpStep.destinations.school_email})</span>
                      </label>
                    )}
                    {otpStep.destinations?.personal_email && (
                      <label className="inline-flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="otpChannel"
                          checked={otpStep.selected_option === 'PERSONAL_EMAIL'}
                          onChange={() => handleResendOtp('PERSONAL_EMAIL')}
                          disabled={resendingOtp || resendCooldown > 0}
                          className="accent-blue-400"
                        />
                        <span>Personal email ({otpStep.destinations.personal_email})</span>
                      </label>
                    )}
                    {otpStep.destinations?.phone && (
                      <label className="inline-flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="radio"
                          name="otpChannel"
                          checked={otpStep.delivery_channel === 'PHONE'}
                          onChange={() => handleResendOtp('PHONE')}
                          disabled={resendingOtp || resendCooldown > 0}
                          className="accent-blue-400"
                        />
                        <span>Phone (SMS) ({otpStep.destinations.phone})</span>
                      </label>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-blue-200/80">
                  <span>
                    {otpStep.delivery_channel === 'PHONE'
                      ? 'It can take up to a minute.'
                      : "Didn't get it? Check your spam/junk folder. It can take a minute or two."}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingDest((v) => !v);
                      setDestInput('');
                    }}
                    className="underline text-white font-semibold cursor-pointer"
                  >
                    Wrong email/number? Change it
                  </button>
                </div>

                {editingDest && (
                  <div className="pt-2 flex flex-col sm:flex-row gap-2">
                    <input
                      type={otpStep.delivery_channel === 'PHONE' ? 'tel' : 'email'}
                      value={destInput}
                      onChange={(e) => setDestInput(e.target.value)}
                      placeholder={
                        otpStep.delivery_channel === 'PHONE'
                          ? '0592007270 or +233592007270'
                          : 'student@stu.ucc.edu.gh'
                      }
                      className="ucc-reg-input flex-1 px-3 py-2 rounded-lg text-white text-xs"
                    />
                    <button
                      type="button"
                      disabled={resendingOtp || !destInput.trim()}
                      onClick={() => handleResendOtp(otpStep.delivery_channel, destInput.trim())}
                      className="px-3 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-bold text-xs cursor-pointer disabled:opacity-50"
                    >
                      Update &amp; Send
                    </button>
                  </div>
                )}
              </div>

              <input
                type="text"
                inputMode="numeric"
                maxLength={6}
                required
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                placeholder="6-digit code"
                className="ucc-reg-input w-full px-4 py-3 rounded-xl text-white text-center font-mono text-lg tracking-[0.4em]"
              />
              <div className="flex flex-col sm:flex-row gap-2.5">
                <button
                  type="submit"
                  disabled={verifyingOtp || otpCode.length !== 6}
                  className="ucc-reg-btn-primary flex-1 py-3 px-4 rounded-xl text-white font-bold text-sm disabled:opacity-60 cursor-pointer"
                >
                  {verifyingOtp ? 'Activating Account...' : 'Verify & Activate Account'}
                </button>
                <button
                  type="button"
                  onClick={() => handleResendOtp()}
                  disabled={resendingOtp || resendCooldown > 0}
                  className="px-4 py-3 rounded-xl bg-white/10 hover:bg-white/20 disabled:opacity-50 text-white text-xs font-bold border border-white/20 cursor-pointer"
                >
                  {resendingOtp
                    ? 'Sending...'
                    : resendCooldown > 0
                    ? `Resend Code (${resendCooldown}s)`
                    : 'Resend Code'}
                </button>
              </div>
            </form>
          )}

          {showAccessRequest && !otpStep && (
            <form onSubmit={handleAccessRequest} className="relative z-10 mt-5 p-4 rounded-2xl bg-slate-950/55 border border-white/20 space-y-3">
              <p className="text-xs font-bold text-white">
                Request Class-List Access (uses the Index Number, Name &amp; Email entered above)
              </p>
              <textarea
                rows={2}
                value={accessReason}
                onChange={(e) => setAccessReason(e.target.value)}
                placeholder="Optional note for your lecturer/admin (e.g. late registration or transferred student)"
                className="ucc-reg-input w-full px-3 py-2 rounded-xl text-white text-xs"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowAccessRequest(false)}
                  className="px-3 py-2 rounded-xl text-xs text-blue-200 hover:text-white cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingAccess}
                  className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold cursor-pointer disabled:opacity-60"
                >
                  {submittingAccess ? 'Submitting...' : 'Submit Access Request'}
                </button>
              </div>
            </form>
          )}

          {/* Bottom Glass Divider & Sign In Link */}
          <div className="relative z-10 mt-6 pt-5 border-t border-white/15 flex items-center justify-center text-xs">
            <Link
              to="/login"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-white/90 hover:text-white font-semibold transition-all"
              style={{
                background: 'rgba(255, 255, 255, 0.08)',
                border: '1px solid rgba(255, 255, 255, 0.16)',
              }}
            >
              <ArrowLeft className="w-3.5 h-3.5 text-blue-300" />
              <span>Already have an account?</span>
              <span className="text-blue-300 underline decoration-blue-400/60 underline-offset-4">
                Sign In
              </span>
            </Link>
          </div>
        </div>

        <p className="mt-4 text-center text-[11px] font-medium text-blue-100/75 tracking-wide drop-shadow">
          AttendX • University of Cape Coast Smart Attendance &amp; Academic Verification Platform
        </p>
      </div>
    </div>
  );
};

export default StudentRegisterPage;
