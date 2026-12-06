import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiRequest } from '@/services/client';
import { AppShell } from '@/components/shells/AppShell';
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Input } from "@/components/ui/input";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Loader2, Save, CheckCircle, Bell, Mail, Smartphone } from 'lucide-react';

interface NotificationPreference {
  id: string;
  user: string;
  alert_frequency: 'instant' | 'daily' | 'weekly' | 'never';
  email_enabled: boolean;
  email_digest_enabled: boolean;
  email_digest_time: string | null;
  in_app_enabled: boolean;
  push_enabled: boolean;
  notify_job_matches: boolean;
  notify_new_jobs: boolean;
  notify_interview_invites: boolean;
  notify_interview_reminders: boolean;
  notify_profile_views: boolean;
  notify_message_responses: boolean;
  notify_application_updates: boolean;
  notify_skill_badges: boolean;
  notify_score_improvements: boolean;
  notify_weekly_digest: boolean;
  quiet_hours_enabled: boolean;
  quiet_hours_start: string | null;
  quiet_hours_end: string | null;
  created_at: string;
  updated_at: string;
}

export default function NotificationPreferences() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  
  const [preference, setPreference] = useState<NotificationPreference | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showSuccess, setShowSuccess] = useState(false);

  // Fetch notification preferences
  const { data: preferenceData } = useQuery({
    queryKey: ['notification-preferences'],
    queryFn: async () => {
      return apiRequest<NotificationPreference>('/notifications/preferences/');
    },
  });

  // Update preference mutation
  const updatePreferenceMutation = useMutation({
    mutationFn: async (data: Partial<NotificationPreference>) => {
      return apiRequest('/notifications/preferences/', {
        method: 'PUT',
        body: data,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['notification-preferences'] });
    },
  });

  useEffect(() => {
    if (preferenceData) {
      setPreference(preferenceData);
    }
    setLoading(false);
  }, [preferenceData]);

  const handleUpdate = (field: string, value: any) => {
    if (!preference) return;
    
    setPreference({
      ...preference,
      [field]: value,
    });
    
    updatePreferenceMutation.mutate({ [field]: value });
  };

  const handleSaveAll = () => {
    if (!preference) return;
    setSaving(true);
    
    updatePreferenceMutation.mutate(preference, {
      onSuccess: () => {
        setSaving(false);
        setShowSuccess(true);
        setTimeout(() => setShowSuccess(false), 3000);
      },
    });
  };

  if (loading) {
    return (
      <AppShell>
        <div className="container flex items-center justify-center py-24" role="status" aria-live="polite">
          <Loader2 className="w-8 h-8 animate-spin text-primary" />
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
    <div className="container mx-auto py-8">
      <div className="mb-6">
        <h1 className="text-heading-1">{t("notifPrefs.title")}</h1>
        <p className="text-muted-foreground mt-1">{t("notifPrefsUi.subtitle")}</p>
      </div>

      {showSuccess && (
        <Alert className="mb-4">
          <CheckCircle className="w-4 h-4" />
          <AlertTitle>{t("notifPrefsUi.success")}</AlertTitle>
          <AlertDescription>{t("notifPrefsUi.saved")}</AlertDescription>
        </Alert>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Frequency Settings */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center">
              <Bell className="w-5 h-5 me-2" />
              {t("notifPrefsUi.frequency")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <Label className="mb-2 block">{t("notifPrefsUi.alertFrequency")}</Label>
              <RadioGroup
                value={preference?.alert_frequency || 'instant'}
                onValueChange={(value) => handleUpdate('alert_frequency', value)}
              >
                <div className="flex items-center space-x-2 mb-2">
                  <RadioGroupItem value="instant" id="instant" />
                  <Label htmlFor="instant">{t("notifPrefsUi.instant")}</Label>
                </div>
                <div className="flex items-center space-x-2 mb-2">
                  <RadioGroupItem value="daily" id="daily" />
                  <Label htmlFor="daily">{t("notifPrefsUi.daily")}</Label>
                </div>
                <div className="flex items-center space-x-2 mb-2">
                  <RadioGroupItem value="weekly" id="weekly" />
                  <Label htmlFor="weekly">{t("notifPrefsUi.weekly")}</Label>
                </div>
                <div className="flex items-center space-x-2">
                  <RadioGroupItem value="never" id="never" />
                  <Label htmlFor="never">{t("notifPrefsUi.never")}</Label>
                </div>
              </RadioGroup>
            </div>

            {preference?.alert_frequency === 'daily' && (
              <div>
                <Label className="mb-2 block">{t("notifPrefsUi.digestTime")}</Label>
                <Input
                  type="time"
                  value={preference.email_digest_time || '09:00'}
                  onChange={(e) => handleUpdate('email_digest_time', e.target.value)}
                />
              </div>
            )}
          </CardContent>
        </Card>

        {/* Channels */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center">
              <Mail className="w-5 h-5 me-2" />
              {t("notifPrefsUi.channels")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <Label>{t("notifPrefsUi.email")}</Label>
                <p className="text-sm text-muted-foreground">{t("notifPrefsUi.emailDesc")}</p>
              </div>
              <Switch
                checked={preference?.email_enabled ?? true}
                onCheckedChange={(checked) => handleUpdate('email_enabled', checked)}
              />
            </div>

            <div className="flex items-center justify-between">
              <div>
                <Label>{t("notifPrefsUi.inApp")}</Label>
                <p className="text-sm text-muted-foreground">{t("notifPrefsUi.inAppDesc")}</p>
              </div>
              <Switch
                checked={preference?.in_app_enabled ?? true}
                onCheckedChange={(checked) => handleUpdate('in_app_enabled', checked)}
              />
            </div>

            <div className="flex items-center justify-between">
              <div>
                <Label>{t("notifPrefsUi.push")}</Label>
                <p className="text-sm text-muted-foreground">{t("notifPrefsUi.pushDesc")}</p>
              </div>
              <Switch
                checked={preference?.push_enabled ?? true}
                onCheckedChange={(checked) => handleUpdate('push_enabled', checked)}
              />
            </div>
          </CardContent>
        </Card>

        {/* Quiet Hours */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center">
              <Smartphone className="w-5 h-5 me-2" />
              {t("notifPrefsUi.quietHours")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <Label>{t("notifPrefsUi.enableQuiet")}</Label>
                <p className="text-sm text-muted-foreground">{t("notifPrefsUi.quietDesc")}</p>
              </div>
              <Switch
                checked={preference?.quiet_hours_enabled ?? false}
                onCheckedChange={(checked) => handleUpdate('quiet_hours_enabled', checked)}
              />
            </div>

            {preference?.quiet_hours_enabled && (
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label className="mb-2 block">{t("notifPrefsUi.startTime")}</Label>
                  <Input
                    type="time"
                    value={preference.quiet_hours_start || '22:00'}
                    onChange={(e) => handleUpdate('quiet_hours_start', e.target.value)}
                  />
                </div>
                <div>
                  <Label className="mb-2 block">{t("notifPrefsUi.endTime")}</Label>
                  <Input
                    type="time"
                    value={preference.quiet_hours_end || '07:00'}
                    onChange={(e) => handleUpdate('quiet_hours_end', e.target.value)}
                  />
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Notification Types */}
      <Card className="mt-6">
        <CardHeader>
          <CardTitle>{t("notifPrefsUi.types")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <NotificationType
            label={t("notifPrefsUi.type0Label")}
            description={t("notifPrefsUi.type0Desc")}
            checked={preference?.notify_job_matches ?? true}
            onChange={(checked) => handleUpdate('notify_job_matches', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type1Label")}
            description={t("notifPrefsUi.type1Desc")}
            checked={preference?.notify_new_jobs ?? true}
            onChange={(checked) => handleUpdate('notify_new_jobs', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type2Label")}
            description={t("notifPrefsUi.type2Desc")}
            checked={preference?.notify_interview_invites ?? true}
            onChange={(checked) => handleUpdate('notify_interview_invites', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type3Label")}
            description={t("notifPrefsUi.type3Desc")}
            checked={preference?.notify_interview_reminders ?? true}
            onChange={(checked) => handleUpdate('notify_interview_reminders', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type4Label")}
            description={t("notifPrefsUi.type4Desc")}
            checked={preference?.notify_profile_views ?? true}
            onChange={(checked) => handleUpdate('notify_profile_views', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type5Label")}
            description={t("notifPrefsUi.type5Desc")}
            checked={preference?.notify_message_responses ?? true}
            onChange={(checked) => handleUpdate('notify_message_responses', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type6Label")}
            description={t("notifPrefsUi.type6Desc")}
            checked={preference?.notify_application_updates ?? true}
            onChange={(checked) => handleUpdate('notify_application_updates', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type7Label")}
            description={t("notifPrefsUi.type7Desc")}
            checked={preference?.notify_skill_badges ?? true}
            onChange={(checked) => handleUpdate('notify_skill_badges', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type8Label")}
            description={t("notifPrefsUi.type8Desc")}
            checked={preference?.notify_score_improvements ?? true}
            onChange={(checked) => handleUpdate('notify_score_improvements', checked)}
          />
          <NotificationType
            label={t("notifPrefsUi.type9Label")}
            description={t("notifPrefsUi.type9Desc")}
            checked={preference?.notify_weekly_digest ?? true}
            onChange={(checked) => handleUpdate('notify_weekly_digest', checked)}
          />
        </CardContent>
      </Card>

      {/* Save Button */}
      <div className="mt-6 flex justify-end">
        <Button onClick={handleSaveAll} disabled={saving || updatePreferenceMutation.isPending}>
          {saving || updatePreferenceMutation.isPending ? (
            <Loader2 className="w-4 h-4 animate-spin me-2" />
          ) : (
            <Save className="w-4 h-4 me-2" />
          )}
          {t("notifPrefsUi.savePrefs")}
        </Button>
      </div>
    </div>
    </AppShell>
  );
}

function NotificationType({ label, description, checked, onChange }: { label: string; description: string; checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <div className="flex items-center justify-between p-3 rounded-lg border hover:bg-accent dark:hover:bg-accent transition-colors">
      <div>
        <Label className="font-medium">{label}</Label>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <Switch checked={checked} onCheckedChange={onChange} />
    </div>
  );
}