import React, { useState, useEffect } from 'react';
import { Plus, Trash2, X, Search, Edit3, Power, Upload } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';

const ManageProgrammes = () => {
  const [programmes, setProgrammes] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [search, setSearch] = useState('');
  const [needsDeptOnly, setNeedsDeptOnly] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingProg, setEditingProg] = useState(null);
  const [prefixForm, setPrefixForm] = useState({ prefix: '', programme_id: '' });
  const [assigning, setAssigning] = useState(false);
  const { addToast } = useToast();

  const [form, setForm] = useState({
    name: '',
    code: '',
    award: '',
    award_code: '',
    department: '',
    degree_type: 'B.Sc.',
    duration_years: 4,
    duration: '4 Years',
    study_mode: 'Full-Time',
    active: true,
  });

  const loadData = async () => {
    try {
      const [pRes, dRes] = await Promise.all([
        api.get('/academics/programmes/?include_inactive=true'),
        api.get('/academics/departments/'),
      ]);
      setProgrammes(pRes.data);
      setDepartments(dRes.data);
      if (dRes.data.length > 0 && !form.department) {
        setForm((prev) => ({ ...prev, department: dRes.data[0].id }));
      }
      if (pRes.data.length > 0 && !prefixForm.programme_id) {
        setPrefixForm((prev) => ({ ...prev, programme_id: pRes.data[0].id }));
      }
    } catch {
      addToast('Failed to load programmes.', 'error');
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const openAdd = () => {
    setEditingProg(null);
    setForm({
      name: '',
      code: '',
      award: '',
      award_code: '',
      department: departments[0]?.id || '',
      degree_type: 'B.Sc.',
      duration_years: 4,
      duration: '4 Years',
      study_mode: 'Full-Time',
      active: true,
    });
    setModalOpen(true);
  };

  const openEdit = (p) => {
    setEditingProg(p);
    setForm({
      name: p.name,
      code: p.code,
      award: p.award || '',
      award_code: p.award_code || '',
      department: p.department || '',
      degree_type: p.degree_type || 'B.Sc.',
      duration_years: p.duration_years || 4,
      duration: p.duration || '',
      study_mode: p.study_mode || '',
      active: p.active,
    });
    setModalOpen(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    try {
      if (editingProg) {
        await api.patch(`/academics/programmes/${editingProg.id}/`, form);
        addToast(`Programme ${form.name} updated!`, 'success');
      } else {
        await api.post('/academics/programmes/', form);
        addToast(`Programme ${form.name} created!`, 'success');
      }
      setModalOpen(false);
      loadData();
    } catch (err) {
      addToast(err.response?.data?.code?.[0] || 'Could not save programme.', 'error');
    }
  };

  const handleToggleActive = async (p) => {
    try {
      await api.patch(`/academics/programmes/${p.id}/`, { active: !p.active });
      addToast(`${p.name} ${p.active ? 'deactivated' : 'activated'}.`, 'info');
      loadData();
    } catch {
      addToast('Could not update programme status.', 'error');
    }
  };

  const handleDelete = async (id, name) => {
    try {
      await api.delete(`/academics/programmes/${id}/`);
      addToast(`Removed ${name}.`, 'info');
      loadData();
    } catch (err) {
      addToast(err.response?.data?.error || 'Failed to remove programme.', 'error');
    }
  };

  const handlePrefixAssign = async (e) => {
    e.preventDefault();
    setAssigning(true);
    try {
      const res = await api.post('/students/assign-programme/prefix/', prefixForm);
      addToast(res.data.detail, 'success');
      loadData();
    } catch (err) {
      addToast(err.response?.data?.error || 'Prefix assignment failed.', 'error');
    } finally {
      setAssigning(false);
    }
  };

  const handleCsvUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const res = await api.post('/students/assign-programme/upload/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      addToast(
        `Assigned ${res.data.assigned} student(s). Unmatched: ${res.data.unmatched?.length || 0}.`,
        'success'
      );
      loadData();
    } catch (err) {
      addToast(err.response?.data?.error || 'CSV upload failed.', 'error');
    } finally {
      e.target.value = '';
    }
  };

  const q = search.trim().toLowerCase();
  const filteredProgrammes = programmes.filter((p) => {
    if (needsDeptOnly && p.department) return false;
    return (
      !q ||
      p.name.toLowerCase().includes(q) ||
      p.code.toLowerCase().includes(q) ||
      (p.department_name || '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">Degree Programmes</h2>
          <p className="text-sm text-slate-500">
            Manage UCC programmes, assign students by index prefix or CSV, and view linked counts
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer">
            <Upload className="w-4 h-4" />
            <span>Upload Student-Programme CSV</span>
            <input type="file" accept=".csv" onChange={handleCsvUpload} className="hidden" />
          </label>
          <button
            onClick={openAdd}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-bold cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>Add Programme</span>
          </button>
        </div>
      </div>

      {/* Prefix-to-Programme Assignment Bar */}
      <form
        onSubmit={handlePrefixAssign}
        className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-end gap-3"
      >
        <div className="flex-1 min-w-[160px]">
          <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
            Index Prefix (e.g. PS/CSC)
          </label>
          <input
            type="text"
            required
            value={prefixForm.prefix}
            onChange={(e) => setPrefixForm({ ...prefixForm, prefix: e.target.value.toUpperCase() })}
            placeholder="PS/CSC"
            className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono text-xs"
          />
        </div>
        <div className="flex-[2] min-w-[220px]">
          <label className="block text-[11px] font-bold uppercase text-slate-500 mb-1">
            Assign Programme
          </label>
          <select
            value={prefixForm.programme_id}
            onChange={(e) => setPrefixForm({ ...prefixForm, programme_id: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
          >
            {programmes.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.code})
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={assigning}
          className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold cursor-pointer"
        >
          {assigning ? 'Assigning...' : 'Assign by Prefix'}
        </button>
      </form>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px] max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search programmes by name, code, or department..."
            className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-300 bg-white text-xs sm:text-sm"
          />
        </div>
        <button
          type="button"
          onClick={() => setNeedsDeptOnly((v) => !v)}
          className={`px-3.5 py-2 rounded-xl text-xs font-bold cursor-pointer ${
            needsDeptOnly
              ? 'bg-amber-600 text-white'
              : 'bg-white border border-slate-300 text-slate-700'
          }`}
        >
          Needs Department ({programmes.filter((p) => !p.department).length})
        </button>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200/90 shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                <th className="py-3.5 px-5">Code</th>
                <th className="py-3.5 px-5">Programme Name</th>
                <th className="py-3.5 px-5">Department</th>
                <th className="py-3.5 px-5">Duration</th>
                <th className="py-3.5 px-5">Students / Courses</th>
                <th className="py-3.5 px-5">Status</th>
                <th className="py-3.5 px-5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200/70 text-xs sm:text-sm">
              {filteredProgrammes.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  <td className="py-3.5 px-5 font-mono font-bold text-indigo-600">{p.code}</td>
                  <td className="py-3.5 px-5 font-bold text-slate-900">{p.name}</td>
                  <td className="py-3.5 px-5 text-slate-600">{p.department_name || '—'}</td>
                  <td className="py-3.5 px-5">{p.duration || `${p.duration_years} Years`}</td>
                  <td className="py-3.5 px-5 font-bold">
                    {p.student_count} / {p.course_count}
                  </td>
                  <td className="py-3.5 px-5">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                        p.active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'
                      }`}
                    >
                      {p.active ? 'Active' : 'Inactive'}
                    </span>
                  </td>
                  <td className="py-3.5 px-5 text-right space-x-1">
                    <button
                      onClick={() => openEdit(p)}
                      className="p-1.5 text-indigo-600 hover:bg-indigo-50 rounded-lg cursor-pointer"
                    >
                      <Edit3 className="w-4 h-4 inline" />
                    </button>
                    <button
                      onClick={() => handleToggleActive(p)}
                      className="p-1.5 text-amber-600 hover:bg-amber-50 rounded-lg cursor-pointer"
                    >
                      <Power className="w-4 h-4 inline" />
                    </button>
                    <button
                      onClick={() => handleDelete(p.id, p.name)}
                      className="p-1.5 text-rose-600 hover:bg-rose-50 rounded-lg cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4 inline" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-md w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-slate-900">
                {editingProg ? 'Edit Degree Programme' : 'Create Degree Programme'}
              </h3>
              <button onClick={() => setModalOpen(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleSave} className="space-y-3 text-xs sm:text-sm">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Programme Name
                </label>
                <input
                  type="text"
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="B.Sc. Cybersecurity"
                  className="w-full px-3 py-2 rounded-xl border border-slate-300"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Programme Code
                  </label>
                  <input
                    type="text"
                    required
                    value={form.code}
                    onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
                    placeholder="BSC-CYB"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Duration</label>
                  <input
                    type="text"
                    value={form.duration}
                    onChange={(e) => setForm({ ...form, duration: e.target.value })}
                    placeholder="4 Years"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Department</label>
                <select
                  value={form.department}
                  onChange={(e) => setForm({ ...form, department: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300"
                >
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="px-4 py-2 rounded-xl bg-slate-100 text-slate-700 font-semibold text-xs"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 rounded-xl bg-indigo-600 text-white font-bold text-xs cursor-pointer"
                >
                  Save Programme
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default ManageProgrammes;
