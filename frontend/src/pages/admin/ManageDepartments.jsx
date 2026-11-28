import React, { useState, useEffect } from 'react';
import { Plus, Trash2, X, Search, Edit3, Power } from 'lucide-react';
import api from '../../services/api';
import { useToast } from '../../context/ToastContext';

const ManageDepartments = () => {
  const [activeTab, setActiveTab] = useState('departments');
  const [colleges, setColleges] = useState([]);
  const [schools, setSchools] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [search, setSearch] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [editingDept, setEditingDept] = useState(null);
  const [collegeModalOpen, setCollegeModalOpen] = useState(false);
  const [editingCollege, setEditingCollege] = useState(null);
  const { addToast } = useToast();

  const [form, setForm] = useState({
    name: '',
    code: '',
    college: '',
    school_faculty: '',
    faculty: '',
    head_of_department: '',
    description: '',
    is_active: true,
  });

  const [collegeForm, setCollegeForm] = useState({
    name: '',
    code: '',
    is_active: true,
  });

  const loadData = async () => {
    try {
      const [cRes, sRes, dRes] = await Promise.all([
        api.get('/academics/colleges/?include_inactive=true'),
        api.get('/academics/schools/?include_inactive=true'),
        api.get('/academics/departments/?include_inactive=true'),
      ]);
      setColleges(cRes.data);
      setSchools(sRes.data);
      setDepartments(dRes.data);
    } catch {
      addToast('Failed to load academic structure.', 'error');
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const openAddDept = () => {
    setEditingDept(null);
    setForm({
      name: '',
      code: '',
      college: colleges[0]?.id || '',
      school_faculty: '',
      faculty: '',
      head_of_department: '',
      description: '',
      is_active: true,
    });
    setModalOpen(true);
  };

  const openEditDept = (d) => {
    setEditingDept(d);
    setForm({
      name: d.name,
      code: d.code,
      college: d.college || '',
      school_faculty: d.school_faculty || '',
      faculty: d.faculty || '',
      head_of_department: d.head_of_department || '',
      description: d.description || '',
      is_active: d.is_active,
    });
    setModalOpen(true);
  };

  const handleSaveDept = async (e) => {
    e.preventDefault();
    const payload = {
      ...form,
      college: form.college || null,
      school_faculty: form.school_faculty || null,
    };
    try {
      if (editingDept) {
        await api.patch(`/academics/departments/${editingDept.id}/`, payload);
        addToast(`Updated department ${form.code}.`, 'success');
      } else {
        await api.post('/academics/departments/', payload);
        addToast(`Department ${form.code} created!`, 'success');
      }
      setModalOpen(false);
      loadData();
    } catch (err) {
      addToast(err.response?.data?.code?.[0] || 'Failed to save department.', 'error');
    }
  };

  const handleToggleDeptActive = async (d) => {
    try {
      await api.patch(`/academics/departments/${d.id}/`, { is_active: !d.is_active });
      addToast(`${d.name} ${d.is_active ? 'deactivated' : 'activated'}.`, 'info');
      loadData();
    } catch {
      addToast('Could not update department status.', 'error');
    }
  };

  const handleDeleteDept = async (id, name) => {
    try {
      await api.delete(`/academics/departments/${id}/`);
      addToast(`Deleted ${name}.`, 'info');
      loadData();
    } catch (err) {
      addToast(err.response?.data?.error || 'Could not delete department.', 'error');
    }
  };

  const handleSaveCollege = async (e) => {
    e.preventDefault();
    try {
      if (editingCollege) {
        await api.patch(`/academics/colleges/${editingCollege.id}/`, collegeForm);
        addToast(`Updated college ${collegeForm.name}.`, 'success');
      } else {
        await api.post('/academics/colleges/', collegeForm);
        addToast(`College ${collegeForm.name} created!`, 'success');
      }
      setCollegeModalOpen(false);
      loadData();
    } catch {
      addToast('Could not save college.', 'error');
    }
  };

  const handleToggleCollegeActive = async (c) => {
    try {
      await api.patch(`/academics/colleges/${c.id}/`, { is_active: !c.is_active });
      addToast(`${c.name} ${c.is_active ? 'deactivated' : 'activated'}.`, 'info');
      loadData();
    } catch {
      addToast('Could not update college status.', 'error');
    }
  };

  const handleDeleteCollege = async (id, name) => {
    try {
      await api.delete(`/academics/colleges/${id}/`);
      addToast(`Deleted ${name}.`, 'info');
      loadData();
    } catch (err) {
      addToast(err.response?.data?.error || 'Could not delete college.', 'error');
    }
  };

  const q = search.trim().toLowerCase();
  const filteredDepts = departments.filter(
    (d) =>
      !q ||
      d.name.toLowerCase().includes(q) ||
      d.code.toLowerCase().includes(q) ||
      (d.college_name || '').toLowerCase().includes(q)
  );
  const filteredColleges = colleges.filter(
    (c) => !q || c.name.toLowerCase().includes(q) || (c.code || '').toLowerCase().includes(q)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-extrabold text-slate-900">
            Colleges &amp; Academic Departments
          </h2>
          <p className="text-sm text-slate-500">
            Manage UCC colleges, schools/faculties, and departments (linked records cannot be deleted)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setActiveTab('departments')}
            className={`px-4 py-2 rounded-xl text-xs font-bold cursor-pointer ${
              activeTab === 'departments'
                ? 'bg-indigo-600 text-white'
                : 'bg-white border border-slate-200 text-slate-700'
            }`}
          >
            Departments ({departments.length})
          </button>
          <button
            onClick={() => setActiveTab('colleges')}
            className={`px-4 py-2 rounded-xl text-xs font-bold cursor-pointer ${
              activeTab === 'colleges'
                ? 'bg-indigo-600 text-white'
                : 'bg-white border border-slate-200 text-slate-700'
            }`}
          >
            Colleges ({colleges.length})
          </button>
          {activeTab === 'departments' ? (
            <button
              onClick={openAddDept}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-bold cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              <span>Add Department</span>
            </button>
          ) : (
            <button
              onClick={() => {
                setEditingCollege(null);
                setCollegeForm({ name: '', code: '', is_active: true });
                setCollegeModalOpen(true);
              }}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs sm:text-sm font-bold cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              <span>Add College</span>
            </button>
          )}
        </div>
      </div>

      <div className="relative max-w-md">
        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name, code, or college..."
          className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-300 bg-white text-xs sm:text-sm"
        />
      </div>

      {activeTab === 'colleges' ? (
        <div className="grid sm:grid-cols-2 gap-6">
          {filteredColleges.map((c) => (
            <div
              key={c.id}
              className="bg-white rounded-2xl border border-slate-200/90 p-6 shadow-xs space-y-4"
            >
              <div className="flex items-start justify-between">
                <div>
                  <span className="px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 font-mono text-xs font-bold">
                    {c.code || 'COLLEGE'}
                  </span>
                  <span
                    className={`ml-2 px-2 py-0.5 rounded-full text-[11px] font-bold ${
                      c.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {c.is_active ? 'Active' : 'Inactive'}
                  </span>
                  <h3 className="text-base font-bold text-slate-900 mt-2">{c.name}</h3>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => {
                      setEditingCollege(c);
                      setCollegeForm({ name: c.name, code: c.code || '', is_active: c.is_active });
                      setCollegeModalOpen(true);
                    }}
                    className="p-1.5 text-indigo-600 hover:bg-indigo-50 rounded-lg cursor-pointer"
                  >
                    <Edit3 className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleToggleCollegeActive(c)}
                    className="p-1.5 text-amber-600 hover:bg-amber-50 rounded-lg cursor-pointer"
                  >
                    <Power className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleDeleteCollege(c.id, c.name)}
                    className="p-1.5 text-rose-500 hover:bg-rose-50 rounded-lg cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
              <div className="pt-3 border-t border-slate-100 grid grid-cols-5 gap-2 text-center text-xs">
                <div>
                  <p className="text-slate-400">Schools</p>
                  <p className="font-bold text-slate-800">{c.school_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Depts</p>
                  <p className="font-bold text-slate-800">{c.department_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Progs</p>
                  <p className="font-bold text-slate-800">{c.programme_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Lecturers</p>
                  <p className="font-bold text-slate-800">{c.lecturer_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Students</p>
                  <p className="font-bold text-slate-800">{c.student_count}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="grid sm:grid-cols-2 gap-6">
          {filteredDepts.map((d) => (
            <div
              key={d.id}
              className="bg-white rounded-2xl border border-slate-200/90 p-6 shadow-xs space-y-4"
            >
              <div className="flex items-start justify-between">
                <div>
                  <span className="px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 font-mono text-xs font-bold">
                    {d.code}
                  </span>
                  <span
                    className={`ml-2 px-2 py-0.5 rounded-full text-[11px] font-bold ${
                      d.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {d.is_active ? 'Active' : 'Inactive'}
                  </span>
                  <h3 className="text-base font-bold text-slate-900 mt-2">{d.name}</h3>
                  <p className="text-xs text-slate-500">
                    {d.college_name ? `${d.college_name} • ` : ''}
                    {d.school_faculty_name || d.faculty}
                  </p>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => openEditDept(d)}
                    className="p-1.5 text-indigo-600 hover:bg-indigo-50 rounded-lg cursor-pointer"
                  >
                    <Edit3 className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleToggleDeptActive(d)}
                    className="p-1.5 text-amber-600 hover:bg-amber-50 rounded-lg cursor-pointer"
                  >
                    <Power className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleDeleteDept(d.id, d.name)}
                    className="p-1.5 text-rose-500 hover:bg-rose-50 rounded-lg cursor-pointer"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
              <p className="text-xs text-slate-600">{d.description}</p>
              <div className="pt-3 border-t border-slate-100 grid grid-cols-4 gap-2 text-center text-xs">
                <div>
                  <p className="text-slate-400">Programmes</p>
                  <p className="font-bold text-slate-800">{d.programme_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Courses</p>
                  <p className="font-bold text-slate-800">{d.course_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Lecturers</p>
                  <p className="font-bold text-slate-800">{d.lecturer_count}</p>
                </div>
                <div>
                  <p className="text-slate-400">Students</p>
                  <p className="font-bold text-slate-800">{d.student_count}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {modalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-md w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-slate-900">
                {editingDept ? 'Edit Academic Department' : 'Create Academic Department'}
              </h3>
              <button onClick={() => setModalOpen(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleSaveDept} className="space-y-3 text-xs sm:text-sm">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Department Name
                </label>
                <input
                  type="text"
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="Department of Economics"
                  className="w-full px-3 py-2 rounded-xl border border-slate-300"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Code</label>
                  <input
                    type="text"
                    required
                    value={form.code}
                    onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
                    placeholder="ECON"
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">College</label>
                  <select
                    value={form.college}
                    onChange={(e) => setForm({ ...form, college: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300"
                  >
                    <option value="">None</option>
                    {colleges.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  School / Faculty
                </label>
                <select
                  value={form.school_faculty}
                  onChange={(e) => setForm({ ...form, school_faculty: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300"
                >
                  <option value="">None / Direct under College</option>
                  {schools.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Head of Department
                </label>
                <input
                  type="text"
                  value={form.head_of_department}
                  onChange={(e) => setForm({ ...form, head_of_department: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300"
                />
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
                  Save Department
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {collegeModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-md w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-slate-900">
                {editingCollege ? 'Edit College' : 'Create College'}
              </h3>
              <button onClick={() => setCollegeModalOpen(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleSaveCollege} className="space-y-3 text-xs sm:text-sm">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">College Name</label>
                <input
                  type="text"
                  required
                  value={collegeForm.name}
                  onChange={(e) => setCollegeForm({ ...collegeForm, name: e.target.value })}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Code</label>
                <input
                  type="text"
                  value={collegeForm.code}
                  onChange={(e) =>
                    setCollegeForm({ ...collegeForm, code: e.target.value.toUpperCase() })
                  }
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 font-mono"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setCollegeModalOpen(false)}
                  className="px-4 py-2 rounded-xl bg-slate-100 text-slate-700 font-semibold text-xs"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 rounded-xl bg-indigo-600 text-white font-bold text-xs cursor-pointer"
                >
                  Save College
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default ManageDepartments;
