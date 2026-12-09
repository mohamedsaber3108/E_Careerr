import { useState, useEffect, useCallback, useRef } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable";
import {
  Loader2, Save, Download, Plus, Trash2, FileUp, GripVertical,
  User, Briefcase, GraduationCap, Wrench, FolderOpen, Award, Globe, Eye, FileText
} from 'lucide-react';
import ResumePreview from '@/components/resume/ResumePreview';

import { apiRequest, apiRequestBlob, downloadBlob } from '@/services/client';
import { useToast } from '@/hooks/use-toast';
import { useTranslation } from 'react-i18next';
import { useIsMobile } from '@/hooks/use-mobile';
import { formatDate, formatTime } from "@/lib/format";

interface Experience {
  id: string;
  company: string;
  title: string;
  start_date: string;
  end_date: string;
  current: boolean;
  description: string;
}

interface Education {
  id: string;
  school: string;
  degree: string;
  field?: string;
  start_date: string;
  end_date: string;
  current: boolean;
  gpa?: string;
}

interface Project {
  id: string;
  name: string;
  description: string;
  url?: string;
  technologies?: string[];
}

interface PersonalInfo {
  full_name: string;
  email: string;
  phone: string;
  location: string;
  linkedin?: string;
  github?: string;
  website?: string;
}

interface Resume {
  id: string;
  title: string;
  template?: { id: string; title: string; category: string } | null;
  personal_info: PersonalInfo;
  summary: string;
  experience: Experience[];
  education: Education[];
  skills: string[];
  projects: Project[];
  certifications: string[];
  languages: string[];
  interests: string[];
  is_public: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}


function generateId() {
  return crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2);
}

export default function ResumeBuilder() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { t, i18n } = useTranslation();
  const previewRef = useRef<HTMLDivElement>(null);
  const isMobile = useIsMobile();
  const [mobileTab, setMobileTab] = useState('edit');

  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);
  const [localData, setLocalData] = useState<Resume | null>(null);
  const [activeTab, setActiveTab] = useState('personal');
  const [selectedTemplate, setSelectedTemplate] = useState('modern');
  const [autoSaveTimer, setAutoSaveTimer] = useState<NodeJS.Timeout | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [lastSaved, setLastSaved] = useState<Date | null>(null);

  const { data: resumesRes, isLoading: resumesLoading } = useQuery({
    queryKey: ['user-resumes'],
    queryFn: () => apiRequest<Resume[]>(`/resume/resumes/`),
  });

  const resumes: Resume[] = resumesRes ?? [];

  const createMutation = useMutation({
    mutationFn: (data: Partial<Resume>) =>
      apiRequest<Resume>(`/resume/resumes/`, { method: 'POST', body: data }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['user-resumes'] });
      if (res?.id) {
        setSelectedResumeId(res.id);
        setLocalData(res);
      }
      toast({ title: t("resumeUi.createdTitle"), description: t("resumeUi.createdDesc") });
    },
    onError: () => toast({ title: t("resumeUi.createFailTitle"), description: t("resumeUi.tryAgain"), variant: 'destructive' }),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<Resume> }) =>
      apiRequest(`/resume/resumes/${id}/update/`, { method: 'PUT', body: data }),
    onSuccess: () => {
      setIsSaving(false);
      setLastSaved(new Date());
      queryClient.invalidateQueries({ queryKey: ['user-resumes'] });
    },
    onError: () => setIsSaving(false),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/resume/resumes/${id}/delete/`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['user-resumes'] });
      setSelectedResumeId(null);
      setLocalData(null);
      toast({ title: t("resumeUi.deletedTitle") });
    },
    onError: () => toast({ title: t("resumeUi.deleteFailTitle"), variant: 'destructive' }),
  });

  const exportMutation = useMutation({
    mutationFn: async ({ resumeId, format }: { resumeId: string; format: string }) => {
      // The export endpoint returns raw file bytes (PDF/DOCX), NOT JSON — using
      // apiRequest here would decode the binary as text and corrupt it. Use the
      // blob-aware helper so we can actually save the file.
      const { blob, filename } = await apiRequestBlob(`/resume/export/`, {
        method: 'POST',
        body: { resume_id: resumeId, format },
      });
      const title = (localData?.title || 'resume').replace(/[^\w.-]+/g, '_');
      downloadBlob(blob, filename || `${title}.${format === 'docx' ? 'docx' : 'pdf'}`);
    },
    onSuccess: () => toast({ title: t("resumeUi.exportTitle"), description: t("resumeUi.exportDesc") }),
    onError: () => toast({ title: t("resumeUi.exportFailTitle"), description: t("resumeUi.tryAgain"), variant: 'destructive' }),
  });

  // JSON Resume (jsonresume.org v1.0.0) download of the selected resume. [SHC-07]
  const exportJsonMutation = useMutation({
    mutationFn: async (resumeId: string) => {
      const { blob, filename } = await apiRequestBlob(`/resume/resumes/${resumeId}/json-resume/`);
      downloadBlob(blob, filename || 'resume.json');
    },
    onSuccess: () => toast({ title: t("resumeUi.exportTitle"), description: t("resumeUi.exportDesc") }),
    onError: () => toast({ title: t("resumeUi.exportFailTitle"), description: t("resumeUi.tryAgain"), variant: 'destructive' }),
  });

  // Select first resume on load
  useEffect(() => {
    if (resumes.length > 0 && !selectedResumeId) {
      setSelectedResumeId(resumes[0].id);
      setLocalData(resumes[0]);
    }
  }, [resumes, selectedResumeId]);

  // Sync selected resume
  useEffect(() => {
    if (selectedResumeId && resumes.length > 0) {
      const found = resumes.find(r => r.id === selectedResumeId);
      if (found && !localData) setLocalData(found);
    }
  }, [selectedResumeId, resumes, localData]);

  // Auto-save with debounce
  const scheduleAutoSave = useCallback((data: Resume) => {
    if (autoSaveTimer) clearTimeout(autoSaveTimer);
    const timer = setTimeout(() => {
      if (data.id) {
        setIsSaving(true);
        updateMutation.mutate({ id: data.id, data });
      }
    }, 1500);
    setAutoSaveTimer(timer);
  }, [autoSaveTimer, updateMutation]);

  const updateField = useCallback(<K extends keyof Resume>(field: K, value: Resume[K]) => {
    setLocalData(prev => {
      if (!prev) return prev;
      const updated = { ...prev, [field]: value };
      scheduleAutoSave(updated);
      return updated;
    });
  }, [scheduleAutoSave]);

  const handleCreate = () => {
    createMutation.mutate({
      title: 'Untitled Resume',
      personal_info: { full_name: '', email: '', phone: '', location: '' },
      summary: '',
      experience: [],
      education: [],
      skills: [],
      projects: [],
      certifications: [],
      languages: [],
      interests: [],
      is_public: false,
    });
  };

  const handleImportFromCV = async () => {
    if (!localData) {
      toast({ title: t("resumeUi.selectFirstTitle"), description: t("resumeUi.selectFirstDesc") });
      return;
    }
    try {
      const res = await apiRequest<{ cv_parsed_data?: any }>('/career/cv/status/');
      const parsed = res?.cv_parsed_data;
      if (!parsed || Object.keys(parsed).length === 0) {
        toast({ title: t("resumeUi.noParsedTitle"), description: t("resumeUi.noParsedDesc"), variant: 'destructive' });
        return;
      }
      {
        setLocalData(prev => {
          if (!prev) return prev;
          const updated = {
            ...prev,
            personal_info: {
              full_name: parsed.name || prev.personal_info.full_name,
              email: parsed.email || prev.personal_info.email,
              phone: parsed.phone || prev.personal_info.phone,
              location: parsed.location || prev.personal_info.location,
              linkedin: parsed.linkedin || prev.personal_info.linkedin,
              github: parsed.github || prev.personal_info.github,
            },
            summary: parsed.summary || prev.summary,
            experience: parsed.experience?.map((e: any) => ({
              id: generateId(),
              company: e.company || '',
              title: e.title || e.position || '',
              start_date: e.start_date || '',
              end_date: e.end_date || '',
              current: e.current || false,
              description: e.description || '',
            })) || prev.experience,
            education: parsed.education?.map((e: any) => ({
              id: generateId(),
              school: e.school || e.institution || '',
              degree: e.degree || '',
              field: e.field || e.major || '',
              start_date: e.start_date || '',
              end_date: e.end_date || '',
              current: false,
              gpa: e.gpa || '',
            })) || prev.education,
            skills: parsed.skills || prev.skills,
            languages: parsed.languages || prev.languages,
            certifications: parsed.certifications || prev.certifications,
          };
          scheduleAutoSave(updated);
          return updated;
        });
        toast({ title: t("resumeUi.importedTitle"), description: t("resumeUi.importedDesc") });
      }
    } catch {
      toast({ title: t("resumeUi.importFailTitle"), description: t("resumeUi.importFailDesc"), variant: 'destructive' });
    }
  };

  if (resumesLoading) {
    return (
      <div className="flex items-center justify-center min-h-[80vh]">
        <Loader2 className="w-8 h-8 animate-spin text-muted-foreground" />
      </div>
    );
  }

  const editorPane = (
    <>
          <div className="h-full flex flex-col md:flex-row">
            {/* Resume list sidebar */}
            <div className="w-full md:w-48 border-b md:border-b-0 md:border-e bg-muted/30 flex flex-col">
              <div className="p-2 border-b">
                <Button size="sm" className="w-full" onClick={handleCreate} disabled={createMutation.isPending}>
                  <Plus className="w-3 h-3 me-1" />
                  {t("resumeBuilder.new")}
                </Button>
              </div>
              <ScrollArea className="flex-1">
                <div className="p-2 space-y-1">
                  {resumes.map((r) => (
                    <div
                      key={r.id}
                      onClick={() => { setSelectedResumeId(r.id); setLocalData(r); }}
                      className={`p-2 rounded text-xs cursor-pointer transition-colors ${
                        selectedResumeId === r.id
                          ? 'bg-primary/10 text-primary font-medium'
                          : 'hover:bg-muted'
                      }`}
                    >
                      <p className="truncate">{r.title || t("resumeBuilder.untitled")}</p>
                      <p className="text-[10px] text-muted-foreground mt-0.5">
                        {formatDate(r.updated_at, i18n.language)}
                      </p>
                    </div>
                  ))}
                </div>
              </ScrollArea>
            </div>

            {/* Editor */}
            <div className="flex-1 overflow-hidden">
              {localData ? (
                <ScrollArea className="h-full">
                  <div className="p-4">
                    <Tabs value={activeTab} onValueChange={setActiveTab}>
                      <TabsList className="grid grid-cols-7 mb-4">
                        <TabsTrigger value="personal" className="text-xs" aria-label={t("resumeBuilder.tabPersonal")} title={t("resumeBuilder.tabPersonal")}><User className="w-3 h-3" /></TabsTrigger>
                        <TabsTrigger value="experience" className="text-xs" aria-label={t("resumeBuilder.tabExperience")} title={t("resumeBuilder.tabExperience")}><Briefcase className="w-3 h-3" /></TabsTrigger>
                        <TabsTrigger value="education" className="text-xs" aria-label={t("resumeBuilder.tabEducation")} title={t("resumeBuilder.tabEducation")}><GraduationCap className="w-3 h-3" /></TabsTrigger>
                        <TabsTrigger value="skills" className="text-xs" aria-label={t("resumeBuilder.tabSkills")} title={t("resumeBuilder.tabSkills")}><Wrench className="w-3 h-3" /></TabsTrigger>
                        <TabsTrigger value="projects" className="text-xs" aria-label={t("resumeBuilder.tabProjects")} title={t("resumeBuilder.tabProjects")}><FolderOpen className="w-3 h-3" /></TabsTrigger>
                        <TabsTrigger value="certs" className="text-xs" aria-label={t("resumeBuilder.tabCerts")} title={t("resumeBuilder.tabCerts")}><Award className="w-3 h-3" /></TabsTrigger>
                        <TabsTrigger value="languages" className="text-xs" aria-label={t("resumeBuilder.tabLanguages")} title={t("resumeBuilder.tabLanguages")}><Globe className="w-3 h-3" /></TabsTrigger>
                      </TabsList>

                      {/* Personal Info */}
                      <TabsContent value="personal" className="space-y-3">
                        <h3 className="font-medium text-sm">{t("resumeBuilder.personalInfo")}</h3>
                        <Input
                          placeholder={t("resumeUi.phName")}
                          value={localData.personal_info.full_name}
                          onChange={(e) => updateField('personal_info', { ...localData.personal_info, full_name: e.target.value })}
                        />
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          <Input
                            placeholder={t("resumeUi.phEmail")}
                            type="email"
                            value={localData.personal_info.email}
                            onChange={(e) => updateField('personal_info', { ...localData.personal_info, email: e.target.value })}
                          />
                          <Input
                            placeholder={t("resumeUi.phPhone")}
                            value={localData.personal_info.phone}
                            onChange={(e) => updateField('personal_info', { ...localData.personal_info, phone: e.target.value })}
                          />
                        </div>
                        <Input
                          placeholder={t("resumeUi.phLocation")}
                          value={localData.personal_info.location}
                          onChange={(e) => updateField('personal_info', { ...localData.personal_info, location: e.target.value })}
                        />
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          <Input
                            placeholder={t("resumeUi.phLinkedin")}
                            value={localData.personal_info.linkedin || ''}
                            onChange={(e) => updateField('personal_info', { ...localData.personal_info, linkedin: e.target.value })}
                          />
                          <Input
                            placeholder={t("resumeUi.phGithub")}
                            value={localData.personal_info.github || ''}
                            onChange={(e) => updateField('personal_info', { ...localData.personal_info, github: e.target.value })}
                          />
                        </div>
                        <Input
                          placeholder={t("resumeUi.phWebsite")}
                          value={localData.personal_info.website || ''}
                          onChange={(e) => updateField('personal_info', { ...localData.personal_info, website: e.target.value })}
                        />
                        <Separator />
                        <h3 className="font-medium text-sm">{t("resumeUi.hSummary")}</h3>
                        <Textarea
                          placeholder={t("resumeUi.phSummary")}
                          value={localData.summary}
                          onChange={(e) => updateField('summary', e.target.value)}
                          className="min-h-[100px]"
                        />
                      </TabsContent>

                      {/* Experience */}
                      <TabsContent value="experience" className="space-y-3">
                        <div className="flex items-center justify-between">
                          <h3 className="font-medium text-sm">{t("resumeUi.hExperience")}</h3>
                          <Button size="sm" variant="outline" onClick={() => {
                            const newExp: Experience = {
                              id: generateId(), company: '', title: '',
                              start_date: '', end_date: '', current: false, description: ''
                            };
                            updateField('experience', [...localData.experience, newExp]);
                          }}>
                            <Plus className="w-3 h-3 me-1" /> {t("resumeBuilder.add")}
                          </Button>
                        </div>
                        {localData.experience.map((exp, idx) => (
                          <Card key={exp.id} className="p-3">
                            <div className="flex items-start gap-2">
                              <GripVertical className="w-4 h-4 mt-2 text-muted-foreground cursor-grab" />
                              <div className="flex-1 space-y-2">
                                <div className="grid grid-cols-2 gap-2">
                                  <Input
                                    placeholder={t("resumeUi.phJobTitle")}
                                    value={exp.title}
                                    onChange={(e) => {
                                      const updated = [...localData.experience];
                                      updated[idx] = { ...exp, title: e.target.value };
                                      updateField('experience', updated);
                                    }}
                                  />
                                  <Input
                                    placeholder={t("resumeUi.phCompany")}
                                    value={exp.company}
                                    onChange={(e) => {
                                      const updated = [...localData.experience];
                                      updated[idx] = { ...exp, company: e.target.value };
                                      updateField('experience', updated);
                                    }}
                                  />
                                </div>
                                <div className="grid grid-cols-3 gap-2 items-center">
                                  <Input
                                    type="month"
                                    value={exp.start_date}
                                    onChange={(e) => {
                                      const updated = [...localData.experience];
                                      updated[idx] = { ...exp, start_date: e.target.value };
                                      updateField('experience', updated);
                                    }}
                                  />
                                  <Input
                                    type="month"
                                    value={exp.end_date}
                                    disabled={exp.current}
                                    onChange={(e) => {
                                      const updated = [...localData.experience];
                                      updated[idx] = { ...exp, end_date: e.target.value };
                                      updateField('experience', updated);
                                    }}
                                  />
                                  <label className="flex items-center gap-1.5 text-xs">
                                    <Switch
                                      checked={exp.current}
                                      onCheckedChange={(checked) => {
                                        const updated = [...localData.experience];
                                        updated[idx] = { ...exp, current: checked, end_date: checked ? '' : exp.end_date };
                                        updateField('experience', updated);
                                      }}
                                    />
                                    {t("resumeUi.current")}
                                  </label>
                                </div>
                                <Textarea
                                  placeholder={t("resumeUi.phExpDesc")}
                                  value={exp.description}
                                  onChange={(e) => {
                                    const updated = [...localData.experience];
                                    updated[idx] = { ...exp, description: e.target.value };
                                    updateField('experience', updated);
                                  }}
                                  className="min-h-[60px] text-sm"
                                />
                              </div>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-8 w-8 text-destructive" aria-label={t("resumeBuilder.remove")}
                                onClick={() => {
                                  updateField('experience', localData.experience.filter((_, i) => i !== idx));
                                }}
                              >
                                <Trash2 className="w-3 h-3" />
                              </Button>
                            </div>
                          </Card>
                        ))}
                        {localData.experience.length === 0 && (
                          <p className="text-sm text-muted-foreground text-center py-8">
                            No experience entries yet. Click "Add" to create one.
                          </p>
                        )}
                      </TabsContent>

                      {/* Education */}
                      <TabsContent value="education" className="space-y-3">
                        <div className="flex items-center justify-between">
                          <h3 className="font-medium text-sm">{t("resumeUi.hEducation")}</h3>
                          <Button size="sm" variant="outline" onClick={() => {
                            const newEdu: Education = {
                              id: generateId(), school: '', degree: '', field: '',
                              start_date: '', end_date: '', current: false, gpa: ''
                            };
                            updateField('education', [...localData.education, newEdu]);
                          }}>
                            <Plus className="w-3 h-3 me-1" /> {t("resumeBuilder.add")}
                          </Button>
                        </div>
                        {localData.education.map((edu, idx) => (
                          <Card key={edu.id} className="p-3">
                            <div className="flex items-start gap-2">
                              <GripVertical className="w-4 h-4 mt-2 text-muted-foreground cursor-grab" />
                              <div className="flex-1 space-y-2">
                                <Input
                                  placeholder={t("resumeUi.phSchool")}
                                  value={edu.school}
                                  onChange={(e) => {
                                    const updated = [...localData.education];
                                    updated[idx] = { ...edu, school: e.target.value };
                                    updateField('education', updated);
                                  }}
                                />
                                <div className="grid grid-cols-2 gap-2">
                                  <Input
                                    placeholder={t("resumeUi.phDegree")}
                                    value={edu.degree}
                                    onChange={(e) => {
                                      const updated = [...localData.education];
                                      updated[idx] = { ...edu, degree: e.target.value };
                                      updateField('education', updated);
                                    }}
                                  />
                                  <Input
                                    placeholder={t("resumeUi.phField")}
                                    value={edu.field || ''}
                                    onChange={(e) => {
                                      const updated = [...localData.education];
                                      updated[idx] = { ...edu, field: e.target.value };
                                      updateField('education', updated);
                                    }}
                                  />
                                </div>
                                <div className="grid grid-cols-3 gap-2 items-center">
                                  <Input
                                    type="month"
                                    value={edu.start_date}
                                    onChange={(e) => {
                                      const updated = [...localData.education];
                                      updated[idx] = { ...edu, start_date: e.target.value };
                                      updateField('education', updated);
                                    }}
                                  />
                                  <Input
                                    type="month"
                                    value={edu.end_date}
                                    disabled={edu.current}
                                    onChange={(e) => {
                                      const updated = [...localData.education];
                                      updated[idx] = { ...edu, end_date: e.target.value };
                                      updateField('education', updated);
                                    }}
                                  />
                                  <Input
                                    placeholder={t("resumeUi.phGpa")}
                                    value={edu.gpa || ''}
                                    onChange={(e) => {
                                      const updated = [...localData.education];
                                      updated[idx] = { ...edu, gpa: e.target.value };
                                      updateField('education', updated);
                                    }}
                                  />
                                </div>
                              </div>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-8 w-8 text-destructive" aria-label={t("resumeBuilder.remove")}
                                onClick={() => {
                                  updateField('education', localData.education.filter((_, i) => i !== idx));
                                }}
                              >
                                <Trash2 className="w-3 h-3" />
                              </Button>
                            </div>
                          </Card>
                        ))}
                        {localData.education.length === 0 && (
                          <p className="text-sm text-muted-foreground text-center py-8">
                            No education entries yet. Click "Add" to create one.
                          </p>
                        )}
                      </TabsContent>

                      {/* Skills */}
                      <TabsContent value="skills" className="space-y-3">
                        <h3 className="font-medium text-sm">{t("resumeUi.hSkills")}</h3>
                        <p className="text-xs text-muted-foreground">{t("resumeUi2.skillHint")}</p>
                        <SkillsInput
                          skills={localData.skills}
                          onChange={(skills) => updateField('skills', skills)}
                        />
                      </TabsContent>

                      {/* Projects */}
                      <TabsContent value="projects" className="space-y-3">
                        <div className="flex items-center justify-between">
                          <h3 className="font-medium text-sm">{t("resumeUi.hProjects")}</h3>
                          <Button size="sm" variant="outline" onClick={() => {
                            const newProj: Project = { id: generateId(), name: '', description: '', url: '', technologies: [] };
                            updateField('projects', [...localData.projects, newProj]);
                          }}>
                            <Plus className="w-3 h-3 me-1" /> {t("resumeBuilder.add")}
                          </Button>
                        </div>
                        {localData.projects.map((proj, idx) => (
                          <Card key={proj.id} className="p-3">
                            <div className="flex items-start gap-2">
                              <div className="flex-1 space-y-2">
                                <div className="grid grid-cols-2 gap-2">
                                  <Input
                                    placeholder={t("resumeUi.phProject")}
                                    value={proj.name}
                                    onChange={(e) => {
                                      const updated = [...localData.projects];
                                      updated[idx] = { ...proj, name: e.target.value };
                                      updateField('projects', updated);
                                    }}
                                  />
                                  <Input
                                    placeholder={t("resumeUi.phUrl")}
                                    value={proj.url || ''}
                                    onChange={(e) => {
                                      const updated = [...localData.projects];
                                      updated[idx] = { ...proj, url: e.target.value };
                                      updateField('projects', updated);
                                    }}
                                  />
                                </div>
                                <Textarea
                                  placeholder={t("resumeUi.phProjectDesc")}
                                  value={proj.description}
                                  onChange={(e) => {
                                    const updated = [...localData.projects];
                                    updated[idx] = { ...proj, description: e.target.value };
                                    updateField('projects', updated);
                                  }}
                                  className="min-h-[50px] text-sm"
                                />
                                <Input
                                  placeholder={t("resumeUi.phTech")}
                                  value={proj.technologies?.join(', ') || ''}
                                  onChange={(e) => {
                                    const updated = [...localData.projects];
                                    updated[idx] = { ...proj, technologies: e.target.value.split(',').map(s => s.trim()).filter(Boolean) };
                                    updateField('projects', updated);
                                  }}
                                />
                              </div>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-8 w-8 text-destructive" aria-label={t("resumeBuilder.remove")}
                                onClick={() => {
                                  updateField('projects', localData.projects.filter((_, i) => i !== idx));
                                }}
                              >
                                <Trash2 className="w-3 h-3" />
                              </Button>
                            </div>
                          </Card>
                        ))}
                        {localData.projects.length === 0 && (
                          <p className="text-sm text-muted-foreground text-center py-8">
                            No projects yet. Click "Add" to showcase your work.
                          </p>
                        )}
                      </TabsContent>

                      {/* Certifications */}
                      <TabsContent value="certs" className="space-y-3">
                        <h3 className="font-medium text-sm">{t("resumeUi.hCerts")}</h3>
                        <TagInput
                          items={localData.certifications}
                          onChange={(certs) => updateField('certifications', certs)}
                          placeholder={t("resumeUi.phCert")}
                        />
                      </TabsContent>

                      {/* Languages */}
                      <TabsContent value="languages" className="space-y-3">
                        <h3 className="font-medium text-sm">{t("resumeUi.hLanguages")}</h3>
                        <TagInput
                          items={localData.languages}
                          onChange={(langs) => updateField('languages', langs)}
                          placeholder={t("resumeUi.phLang")}
                        />
                      </TabsContent>
                    </Tabs>

                    {/* Delete resume */}
                    <Separator className="my-6" />
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <Eye className="w-4 h-4 text-muted-foreground" />
                        <span className="text-sm">{t("resumeUi.public")}</span>
                        <Switch
                          checked={localData.is_public}
                          onCheckedChange={(checked) => updateField('is_public', checked)}
                        />
                      </div>
                      <Button
                        variant="destructive"
                        size="sm"
                        onClick={() => { if (confirm(t("resumeBuilder.deleteConfirm"))) deleteMutation.mutate(localData.id); }}
                      >
                        <Trash2 className="w-3 h-3 me-1" /> {t("resumeBuilder.deleteResume")}
                      </Button>
                    </div>
                  </div>
                </ScrollArea>
              ) : (
                <div className="flex items-center justify-center h-full p-8">
                  <div className="text-center max-w-md">
                    <div className="icon-tile mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl">
                      <FileText className="h-8 w-8 text-primary" />
                    </div>
                    <h3 className="text-heading-3 mb-1.5">
                      {resumes.length === 0 ? t("resumeUi3.buildFirst") : t("resumeUi3.selectOne")}
                    </h3>
                    <p className="text-body text-muted-foreground mb-5">
                      {resumes.length === 0
                        ? 'Create a polished, ATS-friendly resume in minutes — or import your parsed CV to get a head start.'
                        : 'Pick one from the list, or create a new resume to get started.'}
                    </p>
                    <div className="flex items-center justify-center gap-2">
                      <Button onClick={handleCreate} disabled={createMutation.isPending} className="gap-1.5">
                        <Plus className="w-4 h-4" /> Create resume
                      </Button>
                      <Button variant="outline" onClick={handleImportFromCV} className="gap-1.5">
                        <FileUp className="w-4 h-4" /> Import from CV
                      </Button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
    </>
  );

  const previewPane = (
    <>
          <ScrollArea className="h-full bg-muted/20">
            <div className="p-4">
              {localData ? (
                <ResumePreview ref={previewRef} data={localData} template={selectedTemplate} />
              ) : (
                <div className="flex flex-col items-center justify-center h-96 text-center px-8">
                  <div className="w-24 h-32 rounded-lg border-2 border-dashed border-border mb-4 flex items-center justify-center">
                    <FileText className="h-8 w-8 text-muted-foreground/50" />
                  </div>
                  <p className="text-body font-medium text-foreground">{t("resumeUi.livePreview")}</p>
                  <p className="text-caption text-muted-foreground mt-1">
                    {t("resumeUi.previewHint")}
                  </p>
                </div>
              )}
            </div>
          </ScrollArea>
    </>
  );

  const templatePane = (
    <div className="p-4 space-y-2" role="radiogroup" aria-label={t("resumeBuilder.template")}>
      {(["modern", "professional", "creative", "minimalist"] as const).map((k) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={selectedTemplate === k}
          onClick={() => setSelectedTemplate(k)}
          className={`w-full rounded-lg border px-4 py-3 text-start text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
            selectedTemplate === k ? "border-primary bg-primary/10 text-primary font-medium" : "border-border hover:bg-accent"
          }`}
        >
          {t(`resumeBuilder.${k}`)}
        </button>
      ))}
    </div>
  );

  return (
    <div className="min-h-[calc(100dvh-4rem)] md:h-[calc(100dvh-4rem)] flex flex-col">
      {/* Top bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b bg-background">
        <div className="flex items-center gap-3">
          <h1 className="text-lg font-semibold">{t("resumeBuilder.title")}</h1>
          {localData && (
            <Input
              value={localData.title}
              onChange={(e) => updateField('title', e.target.value)}
              className="w-full sm:w-48 h-8 text-sm"
            />
          )}
          {isSaving && <span className="text-xs text-muted-foreground">{t("resumeBuilder.saving")}</span>}
          {!isSaving && lastSaved && (
            <span className="text-xs text-muted-foreground">
              {t("resumeBuilder.saved", { time: formatTime(lastSaved, i18n.language) })}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={handleImportFromCV} title={t("resumeBuilder.importCvTitle")}>
            <FileUp className="w-4 h-4 me-1" />
            {t("resumeBuilder.importCv")}
          </Button>
          <Select value={selectedTemplate} onValueChange={setSelectedTemplate}>
            <SelectTrigger className="hidden md:flex w-32 h-8" aria-label="Template">
              <SelectValue placeholder={t("resumeBuilder.template")} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="modern">{t("resumeBuilder.modern")}</SelectItem>
              <SelectItem value="professional">{t("resumeBuilder.professional")}</SelectItem>
              <SelectItem value="creative">{t("resumeBuilder.creative")}</SelectItem>
              <SelectItem value="minimalist">{t("resumeBuilder.minimalist")}</SelectItem>
            </SelectContent>
          </Select>
          {localData && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={() => exportMutation.mutate({ resumeId: localData.id, format: 'pdf' })}
                disabled={exportMutation.isPending}
              >
                <Download className="w-4 h-4 me-1" />
                {t("resumeBuilder.pdf")}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => exportJsonMutation.mutate(localData.id)}
                disabled={exportJsonMutation.isPending}
              >
                <Download className="w-4 h-4 me-1" />
                {t("resumeBuilder.exportJson")}
              </Button>
              <Button
                size="sm"
                onClick={() => {
                  setIsSaving(true);
                  updateMutation.mutate({ id: localData.id, data: localData });
                }}
                disabled={isSaving}
              >
                <Save className="w-4 h-4 me-1" />
                {t("resumeBuilder.save")}
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Main content: tabs below md, resizable panels from md up */}
      {isMobile ? (
        <Tabs value={mobileTab} onValueChange={setMobileTab} className="flex-1 min-w-0">
          <TabsList className="grid w-full grid-cols-3 rounded-none">
            <TabsTrigger value="edit">{t("resumeUi.mobileEdit")}</TabsTrigger>
            <TabsTrigger value="preview">{t("resumeUi.mobilePreview")}</TabsTrigger>
            <TabsTrigger value="templates">{t("resumeUi.mobileTemplates")}</TabsTrigger>
          </TabsList>
          <TabsContent value="edit" className="mt-0 min-w-0">{editorPane}</TabsContent>
          <TabsContent value="preview" className="mt-0 min-w-0 overflow-x-auto">{previewPane}</TabsContent>
          <TabsContent value="templates" className="mt-0 min-w-0">{templatePane}</TabsContent>
        </Tabs>
      ) : (
      <ResizablePanelGroup direction="horizontal" className="flex-1">
        <ResizablePanel defaultSize={55} minSize={35}>
          {editorPane}
        </ResizablePanel>

        <ResizableHandle withHandle />

        <ResizablePanel defaultSize={45} minSize={30}>
          {previewPane}
        </ResizablePanel>
      </ResizablePanelGroup>
      )}
    </div>
  );
}

function SkillsInput({ skills, onChange }: { skills: string[]; onChange: (s: string[]) => void }) {
  const { t } = useTranslation();
  const [input, setInput] = useState('');

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && input.trim()) {
      e.preventDefault();
      if (!skills.includes(input.trim())) {
        onChange([...skills, input.trim()]);
      }
      setInput('');
    }
  };

  return (
    <div className="space-y-2">
      <Input
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={t("resumeBuilder.skillPlaceholder")}
      />
      <div className="flex flex-wrap gap-1.5">
        {skills.map((skill, i) => (
          <Badge key={i} variant="secondary" className="gap-1">
            {skill}
            <button
              onClick={() => onChange(skills.filter((_, idx) => idx !== i))}
              className="ms-1 rounded-sm hover:text-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              aria-label={`${t("resumeBuilder.remove")} ${skill}`}
            >
              &times;
            </button>
          </Badge>
        ))}
      </div>
    </div>
  );
}

function TagInput({ items, onChange, placeholder }: { items: string[]; onChange: (s: string[]) => void; placeholder: string }) {
  const { t } = useTranslation();
  const [input, setInput] = useState('');

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && input.trim()) {
      e.preventDefault();
      if (!items.includes(input.trim())) {
        onChange([...items, input.trim()]);
      }
      setInput('');
    }
  };

  return (
    <div className="space-y-2">
      <Input
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
      />
      <div className="space-y-1">
        {items.map((item, i) => (
          <div key={i} className="flex items-center justify-between p-2 rounded bg-muted/50">
            <span className="text-sm">{item}</span>
            <Button
              variant="ghost"
              size="icon"
              className="h-6 w-6 text-destructive" aria-label={t("resumeBuilder.remove")}
              onClick={() => onChange(items.filter((_, idx) => idx !== i))}
            >
              <Trash2 className="w-3 h-3" />
            </Button>
          </div>
        ))}
      </div>
    </div>
  );
}
