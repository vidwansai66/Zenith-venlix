import React from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from '../../components/navigation/AppShell';
import { OverviewPage } from './OverviewPage';
import { VisitListPage } from './VisitListPage';
import { HouseholdsPage } from './HouseholdsPage';
import { HouseholdDetailsPage } from './HouseholdDetailsPage';
import { FieldMapPage } from './FieldMapPage';
import { AIAssistantPage } from './AIAssistantPage';
import { MedicinePage } from './MedicinePage';
import { AlertsPage } from './AlertsPage';
import { ProfilePage } from './ProfilePage';
import { MorePage } from './MorePage';
import { QuizPage } from '../../features/quiz/QuizPage';

export const AshaRoutes: React.FC = () => {
  return (
    <AppShell>
      <Routes>
        <Route path="overview" element={<OverviewPage />} />
        <Route path="visits" element={<VisitListPage />} />
        <Route path="households" element={<HouseholdsPage />} />
        <Route path="households/:householdId" element={<HouseholdDetailsPage />} />
        <Route path="field-maps" element={<FieldMapPage />} />
        <Route path="map" element={<Navigate to="/asha/field-maps" replace />} />
        <Route path="assistant" element={<AIAssistantPage />} />
        <Route path="medicine" element={<MedicinePage />} />
        <Route path="medicine/:topicId" element={<MedicinePage />} />
        <Route path="alerts" element={<AlertsPage />} />
        <Route path="more" element={<MorePage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="quiz" element={<QuizPage />} />
        <Route path="*" element={<Navigate to="overview" replace />} />
      </Routes>
    </AppShell>
  );
};
