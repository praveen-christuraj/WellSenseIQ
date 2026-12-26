/// Sign-in. The only place credentials are typed, and the only screen that can
/// start a session.
library;

import 'package:flutter/material.dart';

import '../../../app/app_scope.dart';
import '../../../app/theme/app_theme.dart';
import '../../../app/theme/design_tokens.dart';
import '../../../core/config/app_config.dart';
import '../../../core/errors/app_failure.dart';
import '../../../shared/widgets/state_views.dart';
import '../../../shared/widgets/surface.dart';

class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key, this.notice = ''});

  /// The reason the previous session ended (server text or logout message).
  final String notice;

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _organization = TextEditingController();
  final TextEditingController _email = TextEditingController();
  final TextEditingController _password = TextEditingController();
  bool _obscure = true;
  bool _submitting = false;
  bool _showDemoAccounts = false;
  AppFailure? _failure;

  @override
  void dispose() {
    _organization.dispose();
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_submitting) {
      return;
    }
    setState(() {
      _failure = null;
      _submitting = true;
    });
    try {
      await AppScope.read(context).session.signIn(
            organization: _organization.text,
            email: _email.text,
            password: _password.text,
          );
    } on AppFailure catch (failure) {
      if (mounted) {
        setState(() => _failure = failure);
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _failure = AppFailure(
            FailureKind.unknown,
            'Sign-in could not be completed ($error). Nothing was sent twice.',
          );
        });
      }
    } finally {
      if (mounted) {
        setState(() => _submitting = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = PilotTheme.paletteOf(context);
    final dependencies = AppScope.of(context);
    final notice = widget.notice.isNotEmpty ? widget.notice : dependencies.session.notice;
    return Scaffold(
      backgroundColor: palette.canvas,
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(PilotSpace.lg),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Container(
                        width: 40,
                        height: 40,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: PilotBrand.shade600,
                          borderRadius: BorderRadius.circular(PilotRadius.md),
                        ),
                        child: const Text(
                          'W',
                          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: Colors.white),
                        ),
                      ),
                      const SizedBox(width: PilotSpace.md),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              AppConfig.appTitle,
                              style: TextStyle(
                                fontSize: PilotType.h1,
                                fontWeight: FontWeight.w700,
                                color: palette.text,
                              ),
                            ),
                            Text(
                              AppConfig.pilotStage,
                              style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: PilotSpace.xl),
                  if (notice.isNotEmpty) ...<Widget>[
                    AlertCard(
                      severity: 'info',
                      title: 'Session note',
                      detail: notice,
                    ),
                    const SizedBox(height: PilotSpace.md),
                  ],
                  Container(
                    padding: const EdgeInsets.all(PilotSpace.lg),
                    decoration: BoxDecoration(
                      color: palette.paper,
                      borderRadius: BorderRadius.circular(PilotRadius.md),
                      border: Border.all(color: palette.rule),
                    ),
                    child: Form(
                      key: _formKey,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: <Widget>[
                          Text('Sign in', style: Theme.of(context).textTheme.titleLarge),
                          const SizedBox(height: PilotSpace.xxs),
                          Text(
                            'Use your WellSenseIQ workspace, email and password.',
                            style: TextStyle(fontSize: PilotType.meta, color: palette.muted),
                          ),
                          const SizedBox(height: PilotSpace.lg),
                          TextFormField(
                            controller: _organization,
                            enabled: !_submitting,
                            autocorrect: false,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Workspace',
                              hintText: 'your-workspace-slug',
                              prefixIcon: Icon(Icons.domain_outlined, size: 18),
                            ),
                            validator: (String? value) =>
                                (value == null || value.trim().isEmpty)
                                    ? 'Enter the workspace slug'
                                    : null,
                          ),
                          const SizedBox(height: PilotSpace.md),
                          TextFormField(
                            controller: _email,
                            enabled: !_submitting,
                            autocorrect: false,
                            keyboardType: TextInputType.emailAddress,
                            textInputAction: TextInputAction.next,
                            autofillHints: const <String>[AutofillHints.username],
                            decoration: const InputDecoration(
                              labelText: 'Email',
                              prefixIcon: Icon(Icons.alternate_email, size: 18),
                            ),
                            validator: (String? value) {
                              final text = value?.trim() ?? '';
                              if (text.isEmpty) {
                                return 'Enter your email';
                              }
                              if (!text.contains('@') || text.startsWith('@') || text.endsWith('@')) {
                                return 'Enter a valid email address';
                              }
                              return null;
                            },
                          ),
                          const SizedBox(height: PilotSpace.md),
                          TextFormField(
                            controller: _password,
                            enabled: !_submitting,
                            obscureText: _obscure,
                            autocorrect: false,
                            enableSuggestions: false,
                            textInputAction: TextInputAction.done,
                            autofillHints: const <String>[AutofillHints.password],
                            onFieldSubmitted: (_) => _submit(),
                            decoration: InputDecoration(
                              labelText: 'Password',
                              prefixIcon: const Icon(Icons.lock_outline, size: 18),
                              suffixIcon: IconButton(
                                tooltip: _obscure ? 'Show password' : 'Hide password',
                                onPressed: () => setState(() => _obscure = !_obscure),
                                icon: Icon(
                                  _obscure ? Icons.visibility_outlined : Icons.visibility_off_outlined,
                                  size: 18,
                                ),
                              ),
                            ),
                            validator: (String? value) =>
                                (value == null || value.isEmpty) ? 'Enter your password' : null,
                          ),
                          if (_failure != null) ...<Widget>[
                            const SizedBox(height: PilotSpace.md),
                            FailurePanel(failure: _failure!, compact: true),
                          ],
                          const SizedBox(height: PilotSpace.lg),
                          SizedBox(
                            height: PilotType.touchTarget,
                            child: FilledButton(
                              onPressed: _submitting
                                  ? null
                                  : () {
                                      if (_formKey.currentState?.validate() ?? false) {
                                        _submit();
                                      }
                                    },
                              child: _submitting
                                  ? const SizedBox(
                                      width: 18,
                                      height: 18,
                                      child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                                    )
                                  : const Text('Sign in'),
                            ),
                          ),
                          const SizedBox(height: PilotSpace.sm),
                          MetaLine(
                            text: dependencies.session.isFixture
                                ? 'Synthetic fixture mode: no live API is called and no real '
                                    'workspace data is present.'
                                : 'Approved origin: ${dependencies.config.originText}',
                            icon: Icons.info_outline,
                          ),
                        ],
                      ),
                    ),
                  ),
                  if (dependencies.session.isFixture) ...<Widget>[
                    const SizedBox(height: PilotSpace.md),
                    TextButton.icon(
                      onPressed: () => setState(() => _showDemoAccounts = !_showDemoAccounts),
                      icon: Icon(
                        _showDemoAccounts ? Icons.expand_less : Icons.expand_more,
                        size: 18,
                      ),
                      label: const Text('Synthetic demo accounts'),
                    ),
                    if (_showDemoAccounts)
                      Container(
                        padding: const EdgeInsets.all(PilotSpace.md),
                        decoration: BoxDecoration(
                          color: palette.sunken,
                          borderRadius: BorderRadius.circular(PilotRadius.sm),
                          border: Border.all(color: palette.rule),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: const <Widget>[
                            MetaLine(
                              text: 'Workspace "pilot-demo". Password for every profile: '
                                  'Pilot-readonly-2026',
                              icon: Icons.science_outlined,
                            ),
                            PilotGaps.sm,
                            MetaLine(text: 'manager@wellsenseiq.example \u00b7 plan, budget and actuals'),
                            MetaLine(text: 'rigreader@wellsenseiq.example \u00b7 plan only; money restricted'),
                            MetaLine(text: 'expired@wellsenseiq.example \u00b7 must change password'),
                          ],
                        ),
                      ),
                  ],
                  const SizedBox(height: PilotSpace.lg),
                  MetaLine(
                    text: 'Build ${dependencies.config.buildLabel} \u00b7 ${dependencies.config.dataSourceLabel}',
                    icon: Icons.memory_outlined,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
