/**
 * Job Posting Form Page
 * Phase 3A: Employer Portal
 */
import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ArrowLeft, Save, Send, AlertCircle, Plus, Trash2 } from 'lucide-react';
import { createJobPosting, getJobPosting, updateJobPosting, publishJobPosting, CreateJobPostingData, CustomFormField } from '../../services/employer';
import { AppShell } from '@/components/shells/AppShell';
import { useBack } from '@/components/BackButton';
import { useTheme } from '@/hooks/use-theme';
import { ApplyMethodSection, type ApplyMethod, type ApplyUrlStatus } from '@/components/employer/ApplyMethodSection';
import { applyUrlErrorCode, type ApplyUrlErrorCode } from '@/lib/apply-method-errors';

interface JobPostingFormProps {
  jobId?: number; // If provided, we're editing an existing job
}

const JobPostingForm: React.FC<JobPostingFormProps> = ({ jobId }) => {
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { lang } = useTheme();
  const isAr = lang === 'ar';
  const [applyMethod, setApplyMethod] = useState<ApplyMethod>('quick');
  const [applyStatus, setApplyStatus] = useState<ApplyUrlStatus | undefined>(undefined);
  const [applyCode, setApplyCode] = useState<ApplyUrlErrorCode | null>(null);
  const back = useBack('/app/employer/dashboard');
  const [showPreview, setShowPreview] = useState(false);
  
  const [formData, setFormData] = useState<CreateJobPostingData>({
    title: '',
    description: '',
    requirements: '',
    employment_type: 'full_time',
    experience_level: 'mid',
    remote_type: 'onsite',
    location: '',
    salary_min: undefined,
    salary_max: undefined,
    salary_currency: 'EGP',
    apply_url: '',
    custom_form_fields: [],
  });

  const [errors, setErrors] = useState<Record<string, string>>({});

  // Load existing job if editing
  const { data: existingJob } = useQuery({
    queryKey: ['job-posting', jobId],
    queryFn: () => getJobPosting(jobId!),
    enabled: !!jobId,
  });

  React.useEffect(() => {
    if (existingJob) {
      setFormData({
        title: existingJob.title,
        description: existingJob.description || '',
        requirements: existingJob.requirements || '',
        employment_type: existingJob.employment_type,
        experience_level: existingJob.experience_level,
        remote_type: existingJob.remote_type,
        location: existingJob.location,
        salary_min: existingJob.salary_min || undefined,
        salary_max: existingJob.salary_max || undefined,
        salary_currency: existingJob.salary_currency || 'EGP',
        apply_url: existingJob.apply_url || '',
        custom_form_fields: existingJob.custom_form_fields || [],
      });
      setApplyMethod(existingJob.apply_url ? 'external' : 'quick');
      setApplyStatus(existingJob.apply_url_status);
    }
  }, [existingJob]);

  // Create mutation
  const createMutation = useMutation({
    mutationFn: createJobPosting,
    onSuccess: () => {
      navigate('/app/employer/dashboard');
    },
    onError: (e) => setApplyCode(applyUrlErrorCode(e)),
  });

  // Update mutation
  const updateMutation = useMutation({
    mutationFn: (data: { id: number; data: Partial<CreateJobPostingData> }) =>
      updateJobPosting(data.id, data.data),
    onSuccess: () => {
      navigate('/app/employer/dashboard');
    },
    onError: (e) => setApplyCode(applyUrlErrorCode(e)),
  });

  // Publish mutation
  const publishMutation = useMutation({
    mutationFn: publishJobPosting,
    onSuccess: () => {
      navigate('/app/employer/dashboard');
    },
  });

  // The apply method decides whether a URL is sent at all.
  const payload = (): CreateJobPostingData => ({
    ...formData,
    apply_method: applyMethod,
    apply_url: applyMethod === 'quick' ? '' : formData.apply_url.trim(),
  });

  // Handle form validation
  const validateForm = (): boolean => {
    const newErrors: Record<string, string> = {};

    if (!formData.title.trim()) {
      newErrors.title = t("jobForm.err_title");
    }
    if (!formData.description.trim()) {
      newErrors.description = t("jobForm.err_description");
    }
    if (!formData.requirements.trim()) {
      newErrors.requirements = t("jobForm.err_requirements");
    }
    if (!formData.location.trim()) {
      newErrors.location = t("jobForm.err_location");
    }
    setApplyCode(null);
    if (applyMethod === 'external') {
      if (!formData.apply_url.trim()) {
        setApplyCode('apply_url_required');
        newErrors.apply_url = 'required';
      } else {
        try {
          const u = new URL(formData.apply_url);
          if (u.protocol !== 'https:' && u.protocol !== 'http:') throw new Error('scheme');
        } catch {
          setApplyCode('apply_url_invalid');
          newErrors.apply_url = 'invalid';
        }
      }
    }
    if (formData.salary_min && formData.salary_max && formData.salary_min > formData.salary_max) {
      newErrors.salary_min = t("jobForm.errSalary");
    }

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  // Handle save as draft
  const handleSaveDraft = () => {
    if (!validateForm()) return;

    if (jobId) {
      updateMutation.mutate({ id: jobId, data: payload() });
    } else {
      createMutation.mutate(payload());
    }
  };

  // Handle publish
  const handlePublish = async () => {
    if (!validateForm()) return;

    // First save, then publish
    if (jobId) {
      await updateMutation.mutateAsync({ id: jobId, data: payload() });
      publishMutation.mutate(jobId);
    } else {
      const job = await createMutation.mutateAsync(payload());
      publishMutation.mutate(job.id);
    }
  };

  const isLoading = createMutation.isPending || updateMutation.isPending || publishMutation.isPending;

  return (
    <AppShell>
      <div className="page-shell max-w-4xl">
        {/* Header */}
        <div className="flex items-center gap-3 mb-8">
          <button
            onClick={back}
            className="p-2 hover:bg-accent rounded-lg transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={t("jobPosting.back")}
          >
            <ArrowLeft className="rtl:rotate-180 w-5 h-5" />
          </button>
          <div>
            <h1 className="text-heading-1">
              {jobId ? t("jobPosting.edit") : t("jobPosting.create")}
            </h1>
            <p className="text-body text-muted-foreground mt-1">
              {jobId ? t("jobPosting.editSub") : t("jobPosting.createSub")}
            </p>
          </div>
        </div>

        {/* Form */}
        <div className="paper-card p-6">
          <div className="space-y-6">
            {/* Basic Info */}
            <div>
              <h2 className="text-lg font-semibold text-foreground mb-4">{t("jobForm.basicInfo")}</h2>
              
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.jobTitle")}
                  </label>
                  <input
                    type="text"
                    value={formData.title}
                    onChange={(e) => setFormData({ ...formData, title: e.target.value })}
                    placeholder={t("jobForm.jobTitlePh")}
                    className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent ${
                      errors.title ? 'border-destructive' : 'border-input'
                    }`}
                  />
                  {errors.title && (
                    <p className="text-destructive text-sm mt-1">{errors.title}</p>
                  )}
                </div>

                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.locationLabel")}
                  </label>
                  <input
                    type="text"
                    value={formData.location}
                    onChange={(e) => setFormData({ ...formData, location: e.target.value })}
                    placeholder={t("jobForm.locationPh")}
                    className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent ${
                      errors.location ? 'border-destructive' : 'border-input'
                    }`}
                  />
                  {errors.location && (
                    <p className="text-destructive text-sm mt-1">{errors.location}</p>
                  )}
                </div>
              </div>
            </div>

            {/* Classification */}
            <div>
              <h2 className="text-lg font-semibold text-foreground mb-4">{t("jobForm.classification")}</h2>
              
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.employmentType")}
                  </label>
                  <select
                    aria-label="Employment Type"
                    value={formData.employment_type}
                    onChange={(e) => setFormData({ ...formData, employment_type: e.target.value })}
                    className="w-full px-4 py-3 border border-input rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent"
                  >
                    <option value="full_time">{t("jobForm.opt_full_time")}</option>
                    <option value="part_time">{t("jobForm.opt_part_time")}</option>
                    <option value="contract">{t("jobForm.opt_contract")}</option>
                    <option value="internship">{t("jobForm.opt_internship")}</option>
                    <option value="freelance">{t("jobForm.opt_freelance")}</option>
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.experienceLevel")}
                  </label>
                  <select
                    aria-label="Experience Level"
                    value={formData.experience_level}
                    onChange={(e) => setFormData({ ...formData, experience_level: e.target.value })}
                    className="w-full px-4 py-3 border border-input rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent"
                  >
                    <option value="student">{t("jobForm.opt_student")}</option>
                    <option value="entry">{t("jobForm.opt_entry")}</option>
                    <option value="mid">{t("jobForm.opt_mid")}</option>
                    <option value="senior">{t("jobForm.opt_senior")}</option>
                    <option value="director">{t("jobForm.opt_director")}</option>
                    <option value="c_level">{t("jobForm.opt_c_level")}</option>
                  </select>
                </div>

                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.workType")}
                  </label>
                  <select
                    aria-label="Work Type"
                    value={formData.remote_type}
                    onChange={(e) => setFormData({ ...formData, remote_type: e.target.value })}
                    className="w-full px-4 py-3 border border-input rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent"
                  >
                    <option value="remote">{t("jobForm.opt_remote")}</option>
                    <option value="hybrid">{t("jobForm.opt_hybrid")}</option>
                    <option value="onsite">{t("jobForm.opt_onsite")}</option>
                  </select>
                </div>
              </div>
            </div>

            {/* Salary */}
            <div>
              <h2 className="text-lg font-semibold text-foreground mb-4">{t("jobForm.salaryOptional")}</h2>
              
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.minSalary")}
                  </label>
                  <input
                    type="number"
                    value={formData.salary_min || ''}
                    onChange={(e) => setFormData({ ...formData, salary_min: e.target.value ? parseInt(e.target.value) : undefined })}
                    placeholder={t("jobForm.minSalaryPh")}
                    className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent ${
                      errors.salary_min ? 'border-destructive' : 'border-input'
                    }`}
                  />
                  {errors.salary_min && (
                    <p className="text-destructive text-sm mt-1">{errors.salary_min}</p>
                  )}
                </div>

                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.maxSalary")}
                  </label>
                  <input
                    type="number"
                    value={formData.salary_max || ''}
                    onChange={(e) => setFormData({ ...formData, salary_max: e.target.value ? parseInt(e.target.value) : undefined })}
                    placeholder={t("jobForm.maxSalaryPh")}
                    className="w-full px-4 py-3 border border-input rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.currency")}
                  </label>
                  <select
                    aria-label="Currency"
                    value={formData.salary_currency}
                    onChange={(e) => setFormData({ ...formData, salary_currency: e.target.value })}
                    className="w-full px-4 py-3 border border-input rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent"
                  >
                    <option value="EGP">EGP</option>
                    <option value="USD">USD</option>
                    <option value="EUR">EUR</option>
                    <option value="SAR">SAR</option>
                    <option value="AED">AED</option>
                  </select>
                </div>
              </div>
            </div>

            {/* Description */}
            <div>
              <h2 className="text-lg font-semibold text-foreground mb-4">{t("jobForm.jobDetails")}</h2>
              
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.jobDescription")}
                  </label>
                  <textarea
                    value={formData.description}
                    onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                    rows={6}
                    placeholder={t("jobForm.jobDescriptionPh")}
                    className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent ${
                      errors.description ? 'border-destructive' : 'border-input'
                    }`}
                  />
                  {errors.description && (
                    <p className="text-destructive text-sm mt-1">{errors.description}</p>
                  )}
                </div>

                <div>
                  <label className="block text-sm font-medium text-foreground mb-1">
                    {t("jobForm.requirementsLabel")}
                  </label>
                  <textarea
                    value={formData.requirements}
                    onChange={(e) => setFormData({ ...formData, requirements: e.target.value })}
                    rows={6}
                    placeholder={t("jobForm.requirementsPh")}
                    className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent ${
                      errors.requirements ? 'border-destructive' : 'border-input'
                    }`}
                  />
                  {errors.requirements && (
                    <p className="text-destructive text-sm mt-1">{errors.requirements}</p>
                  )}
                </div>
              </div>
            </div>

            {/* How candidates apply */}
            <ApplyMethodSection
              isAr={isAr}
              method={applyMethod}
              url={formData.apply_url}
              errorCode={applyCode}
              status={applyStatus}
              onMethod={(m) => { setApplyMethod(m); setApplyCode(null); }}
              onUrl={(v) => { setFormData({ ...formData, apply_url: v }); setApplyCode(null); }}
            />

            {/* Screening Questions */}
            <div>
              <h2 className="text-lg font-semibold text-foreground mb-2">{t("jobForm.screening")}</h2>
              <p className="text-sm text-muted-foreground mb-4">
                {t("jobForm.screeningHint")}
              </p>

              <div className="space-y-4">
                {(formData.custom_form_fields || []).map((field, index) => (
                  <div key={field.id} className="border border-border rounded-lg p-4 space-y-3">
                    <div className="flex items-start justify-between">
                      <span className="text-sm font-medium text-muted-foreground">{t("jobForm.question", { n: index + 1 })}</span>
                      <button
                        type="button"
                        onClick={() => {
                          const updated = [...(formData.custom_form_fields || [])];
                          updated.splice(index, 1);
                          setFormData({ ...formData, custom_form_fields: updated });
                        }}
                        className="text-destructive hover:text-destructive/80 p-1 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        aria-label={t("jobPosting.removeField")}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1">{t("jobForm.fieldLabel")}</label>
                        <input
                          type="text"
                          value={field.label}
                          onChange={(e) => {
                            const updated = [...(formData.custom_form_fields || [])];
                            updated[index] = { ...updated[index], label: e.target.value };
                            setFormData({ ...formData, custom_form_fields: updated });
                          }}
                          placeholder={t("jobForm.fieldLabelPh")}
                          className="w-full px-3 py-2 border border-input rounded-lg text-sm focus:ring-2 focus:ring-ring focus:border-transparent"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1">{t("jobForm.fieldType")}</label>
                        <select
                          aria-label="Type"
                          value={field.type}
                          onChange={(e) => {
                            const updated = [...(formData.custom_form_fields || [])];
                            updated[index] = { ...updated[index], type: e.target.value as CustomFormField['type'] };
                            setFormData({ ...formData, custom_form_fields: updated });
                          }}
                          className="w-full px-3 py-2 border border-input rounded-lg text-sm focus:ring-2 focus:ring-ring focus:border-transparent"
                        >
                          <option value="text">{t("jobForm.type_text")}</option>
                          <option value="textarea">{t("jobForm.type_textarea")}</option>
                          <option value="yes_no">{t("jobForm.type_yes_no")}</option>
                          <option value="select">{t("jobForm.type_select")}</option>
                          <option value="multiselect">{t("jobForm.type_multiselect")}</option>
                          <option value="number">{t("jobForm.type_number")}</option>
                          <option value="date">{t("jobForm.type_date")}</option>
                          <option value="url">{t("jobForm.type_url")}</option>
                        </select>
                      </div>
                    </div>

                    {(field.type === 'select' || field.type === 'multiselect') && (
                      <div>
                        <label className="block text-xs font-medium text-muted-foreground mb-1">
                          {t("jobForm.options")}
                        </label>
                        <input
                          type="text"
                          value={(field.options || []).join(', ')}
                          onChange={(e) => {
                            const updated = [...(formData.custom_form_fields || [])];
                            updated[index] = {
                              ...updated[index],
                              options: e.target.value.split(',').map((s) => s.trim()).filter(Boolean),
                            };
                            setFormData({ ...formData, custom_form_fields: updated });
                          }}
                          placeholder={t("jobForm.optionsPh")}
                          className="w-full px-3 py-2 border border-input rounded-lg text-sm focus:ring-2 focus:ring-ring focus:border-transparent"
                        />
                      </div>
                    )}

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <div className="flex items-center gap-2">
                        <input
                          type="checkbox"
                          id={`required-${field.id}`}
                          checked={field.required}
                          onChange={(e) => {
                            const updated = [...(formData.custom_form_fields || [])];
                            updated[index] = { ...updated[index], required: e.target.checked };
                            setFormData({ ...formData, custom_form_fields: updated });
                          }}
                          className="rounded border-input"
                        />
                        <label htmlFor={`required-${field.id}`} className="text-xs text-muted-foreground">{t("jobForm.required")}</label>
                      </div>

                      <div className="md:col-span-2">
                        <label className="block text-xs font-medium text-muted-foreground mb-1">
                          {t("jobForm.knockout")}
                        </label>
                        <input
                          type="text"
                          value={field.knockout_value || ''}
                          onChange={(e) => {
                            const updated = [...(formData.custom_form_fields || [])];
                            updated[index] = {
                              ...updated[index],
                              knockout_value: e.target.value || undefined,
                            };
                            setFormData({ ...formData, custom_form_fields: updated });
                          }}
                          placeholder={field.type === 'yes_no' ? t("jobForm.knockoutPhYesNo") : t("jobForm.knockoutPh")}
                          className="w-full px-3 py-2 border border-input rounded-lg text-sm focus:ring-2 focus:ring-ring focus:border-transparent"
                        />
                      </div>
                    </div>
                  </div>
                ))}

                <button
                  type="button"
                  onClick={() => {
                    const newField: CustomFormField = {
                      id: `field_${Date.now()}`,
                      type: 'yes_no',
                      label: '',
                      required: true,
                    };
                    setFormData({
                      ...formData,
                      custom_form_fields: [...(formData.custom_form_fields || []), newField],
                    });
                  }}
                  className="w-full px-4 py-3 border-2 border-dashed border-input rounded-lg text-muted-foreground hover:border-primary/40 hover:text-primary transition flex items-center justify-center gap-2"
                >
                  <Plus className="w-4 h-4" />
                  {t("jobForm.addQuestion")}
                </button>
              </div>
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center justify-between mt-8 pt-6 border-t">
            <button
              type="button"
              onClick={back}
              className="px-4 py-2 text-foreground hover:bg-accent rounded-lg transition"
            >
              {t("jobForm.cancel")}
            </button>
            
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={handleSaveDraft}
                disabled={isLoading}
                className="px-4 py-2 border border-input text-foreground rounded-lg hover:bg-accent disabled:opacity-50 flex items-center gap-2"
              >
                <Save className="w-4 h-4" />
                {t("jobForm.saveDraft")}
              </button>
              
              <button
                type="button"
                onClick={handlePublish}
                disabled={isLoading}
                className="px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90 disabled:opacity-50 flex items-center gap-2"
              >
                <Send className="w-4 h-4 rtl:-scale-x-100" />
                {t("jobForm.submitReview")}
              </button>
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
};

export default JobPostingForm;