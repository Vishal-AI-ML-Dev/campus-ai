"use client";

// Department -> Section picker, shared by the analytics staff panel.
import { useEffect, useState } from "react";

import { describeApiError, type DescribedApiError } from "@/lib/apiErrors";
import { LoadFailure } from "@/components/ui/states";
import {
  Department,
  Section,
  listDepartments,
  listSections,
} from "./analyticsApi";

type Props = {
  onSection: (sectionId: number | null) => void;
};

export default function SectionPicker({ onSection }: Props) {
  const [departments, setDepartments] = useState<Department[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [deptId, setDeptId] = useState<number | "">("");
  const [sectionId, setSectionId] = useState<number | "">("");
  const [failure, setFailure] = useState<DescribedApiError | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    listDepartments()
      .then(setDepartments)
      .catch((e) =>
        setFailure(describeApiError(e, "We couldn't load the departments.")),
      );
  }, [attempt]);

  useEffect(() => {
    if (deptId === "") {
      setSections([]);
      setSectionId("");
      onSection(null);
      return;
    }
    listSections(Number(deptId))
      .then(setSections)
      .catch((e) =>
        setFailure(describeApiError(e, "We couldn't load the sections.")),
      );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deptId, attempt]);

  function onSectionChange(value: string) {
    const id = value === "" ? "" : Number(value);
    setSectionId(id);
    onSection(id === "" ? null : id);
  }

  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="flex flex-col text-xs font-medium text-gray-500 dark:text-slate-400">
        Department
        <select
          value={deptId}
          onChange={(e) =>
            setDeptId(e.target.value === "" ? "" : Number(e.target.value))
          }
          className="mt-1 rounded border border-gray-300 dark:border-white/15 px-2 py-1 text-sm font-normal text-slate-900 dark:text-slate-100"
        >
          <option value="">Select department</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} ({d.code})
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col text-xs font-medium text-gray-500 dark:text-slate-400">
        Section
        <select
          value={sectionId}
          onChange={(e) => onSectionChange(e.target.value)}
          disabled={deptId === ""}
          className="mt-1 rounded border border-gray-300 dark:border-white/15 px-2 py-1 text-sm font-normal text-slate-900 dark:text-slate-100 disabled:opacity-50"
        >
          <option value="">Select section</option>
          {sections.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
              {s.year ? ` - Year ${s.year}` : ""}
            </option>
          ))}
        </select>
      </label>
      {failure ? (
        <LoadFailure
          failure={failure}
          onRetry={() => {
            setFailure(null);
            setAttempt((n) => n + 1);
          }}
        />
      ) : null}
    </div>
  );
}
