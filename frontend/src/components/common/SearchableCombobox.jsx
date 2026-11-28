import React, { useState, useRef, useEffect, useId, useMemo } from 'react';
import { ChevronDown, X, Search } from 'lucide-react';

const normalizeText = (str) =>
  (str || '')
    .toLowerCase()
    .replace(/[^\w\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

const isTypoMatch = (queryToken, targetText) => {
  if (!queryToken) return true;
  if (targetText.includes(queryToken)) return true;
  if (queryToken.length < 4) return false;
  const words = targetText.split(' ');
  return words.some((w) => {
    if (Math.abs(w.length - queryToken.length) > 2) return false;
    let mismatches = 0;
    const minLen = Math.min(w.length, queryToken.length);
    for (let i = 0; i < minLen; i++) {
      if (w[i] !== queryToken[i]) mismatches++;
      if (mismatches > 2) return false;
    }
    return mismatches + Math.abs(w.length - queryToken.length) <= 2;
  });
};

export const matchesQuery = (query, searchableFields) => {
  const normQ = normalizeText(query);
  if (!normQ) return true;
  const haystack = normalizeText(searchableFields.filter(Boolean).join(' '));
  if (haystack.includes(normQ)) return true;
  const tokens = normQ.split(' ');
  return tokens.every((tok) => isTypoMatch(tok, haystack));
};

const SearchableCombobox = ({
  label,
  placeholder = 'Type to search...',
  options = [],
  value = '',
  onChange,
  getOptionValue = (o) => o.id,
  getOptionLabel = (o) => o.name,
  getOptionSubtitle = () => '',
  getOptionGroup = null,
  getSearchFields = (o) => [o.name],
  icon: Icon = Search,
  emptyText = 'No results found',
  disabled = false,
  className = '',
  inputClassName = '',
  dropdownFooter = null,
}) => {
  const inputId = useId();
  const listboxId = useId();
  const containerRef = useRef(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);

  const selectedOption = useMemo(
    () => options.find((o) => String(getOptionValue(o)) === String(value)) || null,
    [options, value, getOptionValue]
  );

  useEffect(() => {
    if (!open) {
      setQuery(selectedOption ? getOptionLabel(selectedOption) : '');
    }
  }, [selectedOption, open, getOptionLabel]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  const filtered = useMemo(() => {
    const q = open && selectedOption && query === getOptionLabel(selectedOption) ? '' : query;
    return options.filter((o) => matchesQuery(q, getSearchFields(o)));
  }, [options, query, open, selectedOption, getOptionLabel, getSearchFields]);

  const grouped = useMemo(() => {
    if (!getOptionGroup) return [{ group: null, items: filtered }];
    const map = new Map();
    for (const item of filtered) {
      const grp = getOptionGroup(item) || 'Other';
      if (!map.has(grp)) map.set(grp, []);
      map.get(grp).push(item);
    }
    return Array.from(map.entries()).map(([group, items]) => ({ group, items }));
  }, [filtered, getOptionGroup]);

  const flatItems = useMemo(
    () => grouped.flatMap((g) => g.items),
    [grouped]
  );

  useEffect(() => {
    setActiveIndex(0);
  }, [query, open]);

  const selectItem = (item) => {
    onChange(getOptionValue(item), item);
    setQuery(getOptionLabel(item));
    setOpen(false);
  };

  const handleClear = (e) => {
    e.stopPropagation();
    onChange('', null);
    setQuery('');
    setOpen(true);
  };

  const handleKeyDown = (e) => {
    if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      setOpen(true);
      return;
    }
    if (!open) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (flatItems.length ? (prev + 1) % flatItems.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) =>
        flatItems.length ? (prev - 1 + flatItems.length) % flatItems.length : 0
      );
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (flatItems[activeIndex]) {
        selectItem(flatItems[activeIndex]);
      }
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setOpen(false);
    }
  };

  let runningIdx = -1;

  return (
    <div ref={containerRef} className={`relative w-full ${className}`}>
      {label && (
        <label htmlFor={inputId} className="sr-only">
          {label}
        </label>
      )}
      <div className="relative">
        <Icon className="w-4 h-4 text-blue-200/80 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          id={inputId}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-activedescendant={
            open && flatItems[activeIndex] ? `${listboxId}-opt-${activeIndex}` : undefined
          }
          disabled={disabled}
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            if (!open) setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className={`w-full min-h-[44px] pl-10 pr-16 py-2.5 rounded-xl text-sm font-medium ${inputClassName}`}
        />
        <div className="absolute right-2.5 top-1/2 -translate-y-1/2 flex items-center gap-1">
          {(value || query) && !disabled && (
            <button
              type="button"
              onClick={handleClear}
              aria-label={`Clear ${label || 'selection'}`}
              className="p-1.5 rounded-lg text-blue-200/80 hover:text-white hover:bg-white/10 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            tabIndex={-1}
            aria-label={`Toggle ${label || 'options'}`}
            onClick={() => !disabled && setOpen((o) => !o)}
            className="p-1.5 rounded-lg text-blue-200/80 hover:text-white cursor-pointer"
          >
            <ChevronDown className={`w-4 h-4 transition-transform ${open ? 'rotate-180' : ''}`} />
          </button>
        </div>
      </div>

      {open && (
        <div
          id={listboxId}
          role="listbox"
          aria-label={label}
          className="absolute z-50 mt-1.5 w-full max-h-72 overflow-y-auto rounded-2xl bg-slate-900 border border-slate-700 shadow-2xl text-left"
        >
          {flatItems.length === 0 ? (
            <div className="px-4 py-3 text-xs text-slate-300">{emptyText}</div>
          ) : (
            grouped.map((grp) => (
              <div key={grp.group || 'all'}>
                {grp.group && (
                  <div className="px-3.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-blue-300 bg-slate-950/70 sticky top-0 border-b border-slate-800">
                    {grp.group}
                  </div>
                )}
                {grp.items.map((item) => {
                  runningIdx += 1;
                  const idx = runningIdx;
                  const itemVal = getOptionValue(item);
                  const isSelected = String(itemVal) === String(value);
                  const isActive = idx === activeIndex;
                  const sub = getOptionSubtitle(item);
                  return (
                    <button
                      key={itemVal}
                      id={`${listboxId}-opt-${idx}`}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => selectItem(item)}
                      className={`w-full text-left px-3.5 py-2.5 min-h-[44px] flex flex-col justify-center border-b border-slate-800/60 last:border-b-0 transition-colors cursor-pointer ${
                        isActive
                          ? 'bg-blue-600/40 text-white'
                          : isSelected
                          ? 'bg-blue-900/40 text-blue-100'
                          : 'text-slate-100 hover:bg-slate-800'
                      }`}
                    >
                      <span className="text-xs sm:text-sm font-semibold leading-snug">
                        {getOptionLabel(item)}
                      </span>
                      {sub && <span className="text-[11px] text-slate-400 mt-0.5">{sub}</span>}
                    </button>
                  );
                })}
              </div>
            ))
          )}
          {dropdownFooter && (
            <div className="p-2 border-t border-slate-800 bg-slate-950/90 sticky bottom-0">
              {dropdownFooter}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default SearchableCombobox;

