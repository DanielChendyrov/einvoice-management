import { HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { LanguageService } from '@core/services/language.service';

/**
 * Attaches an <code>Accept-Language</code> header to every outbound request so
 * the backend's RequestLocalizationMiddleware resolves messages in the same
 * language the user has selected in the UI.
 */
export const acceptLanguageInterceptor: HttpInterceptorFn = (req, next) => {
  const language = inject(LanguageService).current();

  const cloned = req.clone({
    setHeaders: { 'Accept-Language': language },
  });

  return next(cloned);
};
