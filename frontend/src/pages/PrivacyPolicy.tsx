import React from 'react';
import { ArrowLeft, Shield, Lock, Eye, FileText, Database, AlertCircle } from 'lucide-react';
import { PageId } from '../components/Header';

interface PrivacyPolicyProps {
  onNavigate: (page: PageId) => void;
}

export const PrivacyPolicy: React.FC<PrivacyPolicyProps> = ({ onNavigate }) => {
  return (
    <div className="max-w-4xl mx-auto space-y-8 pb-20 pt-4">
      {/* Top Breadcrumb & Header */}
      <div className="space-y-4">
        <button
          onClick={() => onNavigate('landing')}
          className="inline-flex items-center gap-2 text-sm font-semibold text-blue-700 hover:text-blue-900 transition cursor-pointer"
        >
          <ArrowLeft size={16} /> Back to MIND-OS
        </button>

        <div className="bg-white p-8 rounded-2xl border border-neutral-200 shadow-sm space-y-4">
          <div className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-bold uppercase tracking-wider text-blue-700">
            <Shield size={14} /> Data Privacy & Student Protection
          </div>
          <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-neutral-900">
            MIND-OS Privacy Policy
          </h1>
          <p className="text-sm text-neutral-500">
            Prototype information · Last Updated: December 27, 2026
          </p>
          <p className="text-base text-neutral-600 leading-relaxed">
            MIND-OS is an educational software prototype. It is not certified as compliant with FERPA, DPDP, COPPA, or other privacy laws.
            Do not enter real student information until your organization has reviewed the deployment, privacy terms, consent, and security controls.
          </p>
        </div>
      </div>

      {/* Core Privacy Principles */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="bg-white p-6 rounded-xl border border-neutral-200 space-y-2.5">
          <div className="w-10 h-10 rounded-lg bg-emerald-50 text-emerald-700 flex items-center justify-center">
            <Lock size={20} />
          </div>
          <h2 className="text-base font-bold text-neutral-900">Avoid Real Student Data</h2>
          <p className="text-xs text-neutral-600 leading-relaxed">
          The prototype stores responses and educator notes in PostgreSQL. Operators are responsible for access, hosting, backups, and retention.
          </p>
        </div>

        <div className="bg-white p-6 rounded-xl border border-neutral-200 space-y-2.5">
          <div className="w-10 h-10 rounded-lg bg-blue-50 text-blue-700 flex items-center justify-center">
            <Eye size={20} />
          </div>
          <h2 className="text-base font-bold text-neutral-900">Exploratory Signals</h2>
          <p className="text-xs text-neutral-600 leading-relaxed">
            The live engine uses rules for selected concepts and authored Bayesian updates. It is not independently validated or calibrated.
          </p>
        </div>

        <div className="bg-white p-6 rounded-xl border border-neutral-200 space-y-2.5">
          <div className="w-10 h-10 rounded-lg bg-purple-50 text-purple-700 flex items-center justify-center">
            <Shield size={20} />
          </div>
          <h2 className="text-base font-bold text-neutral-900">Tenant-Scoped API</h2>
          <p className="text-xs text-neutral-600 leading-relaxed">
            Production API requests use configured API keys and PostgreSQL row-level tenant isolation. The browser UI does not have production login.
          </p>
        </div>
      </div>

      {/* Detailed Policy Sections */}
      <div className="bg-white p-8 sm:p-10 rounded-2xl border border-neutral-200 shadow-sm space-y-8 divide-y divide-neutral-100 text-neutral-700 text-sm leading-relaxed">
        
        {/* Section 1 */}
        <div className="space-y-3 pt-0">
          <h2 className="text-xl font-bold text-neutral-900 flex items-center gap-2">
            <Database size={18} className="text-blue-600" />
            1. Information We Collect
          </h2>
          <p>
            When the prototype is used, the application may store:
          </p>
          <ul className="list-disc pl-5 space-y-1.5 text-neutral-600">
            <li><strong>Classroom Response Data:</strong> Student answers to diagnostic questions, multiple-choice selections, and typed or step-by-step reasoning explanations.</li>
            <li><strong>Session Data:</strong> Student identifiers and names supplied by the caller, answers, explanations, steps, confidence values, and follow-up responses.</li>
            <li><strong>Educator Data:</strong> Class checks, submissions, and teacher review notes.</li>
            <li><strong>Audit Data:</strong> Authenticated API key names, roles, tenant IDs, request methods, paths, status codes, and timestamps.</li>
          </ul>
        </div>

        {/* Section 2 */}
        <div className="space-y-3 pt-6">
          <h2 className="text-xl font-bold text-neutral-900 flex items-center gap-2">
            <FileText size={18} className="text-blue-600" />
            2. How We Use Diagnostic Signals
          </h2>
          <p>
            The live implementation applies deterministic rules to selected question concepts and updates candidate probabilities using authored likelihood ratios. The 50-entry taxonomy is a reference catalog, not a claim of complete detection or empirical validation:
          </p>
          <ul className="list-disc pl-5 space-y-1.5 text-neutral-600">
            <li>Outputs are exploratory instructional signals and should not be treated as validated measures, diagnoses, grades, or student traits.</li>
            <li>The system does not implement a trained live AI model or autonomous high-stakes decision process.</li>
            <li>Operators must review the rules, authored probabilities, and intended use before using the prototype with learners.</li>
          </ul>
        </div>

        {/* Section 3 */}
        <div className="space-y-3 pt-6">
          <h2 className="text-xl font-bold text-neutral-900 flex items-center gap-2">
            <Lock size={18} className="text-blue-600" />
            3. Data Storage & Encryption
          </h2>
          <p>
            PostgreSQL row-level security scopes records by tenant. Production API access uses environment-configured service keys with student, teacher, and admin roles. API keys are not a browser login system. TLS must be configured at the deployment proxy, and database/backup encryption at rest depends on the operator's hosting provider; this repository does not configure or verify either.
          </p>
        </div>

        {/* Section 4 */}
        <div className="space-y-3 pt-6">
          <h2 className="text-xl font-bold text-neutral-900 flex items-center gap-2">
            <AlertCircle size={18} className="text-blue-600" />
            4. Data Retention & Right to Deletion
          </h2>
          <p>
            Authorized API callers can export a student's profile, sessions, attempts, and class submissions with <code>GET /api/privacy/student/{'{'}student_id{'}'}/export</code>, or delete those records with <code>DELETE /api/privacy/student/{'{'}student_id{'}'}</code>. Deletion does not erase backups or audit records and is not a legal-rights determination. Configure backups and retention with your hosting provider; no automatic retention period or 30-day purge is configured by default.
          </p>
        </div>

        {/* Section 5 */}
        <div className="space-y-3 pt-6">
          <h2 className="text-xl font-bold text-neutral-900 flex items-center gap-2">
            <Shield size={18} className="text-blue-600" />
            5. Contact Privacy Office
          </h2>
          <p>
            This software prototype has no staffed privacy office or support contact configured. Operators must provide their own support and privacy contact before distributing a deployment.
          </p>
          <div className="mt-3 p-4 rounded-xl bg-neutral-50 border border-neutral-200 text-xs font-mono text-neutral-800">
            No product privacy contact is configured.
          </div>
        </div>
      </div>

      {/* Bottom Action */}
      <div className="flex justify-center pt-2">
        <button
          onClick={() => onNavigate('landing')}
          className="px-6 py-2.5 bg-neutral-900 hover:bg-neutral-800 text-white text-sm font-semibold rounded-full transition shadow-sm cursor-pointer"
        >
          Return to platform
        </button>
      </div>
    </div>
  );
};
