import { ApplicationConfig, importProvidersFrom, inject, provideAppInitializer } from '@angular/core';
import { provideRouter } from '@angular/router';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { TranslateModule, TranslateLoader } from '@ngx-translate/core';
import { TranslateHttpLoader } from '@ngx-translate/http-loader';
import { routes } from './app.routes';
import { jwtInterceptor } from '@core/interceptors/jwt.interceptor';
import { acceptLanguageInterceptor } from '@core/interceptors/accept-language.interceptor';
import { LanguageService } from '@core/services/language.service';

/**
 * Loads translations from <code>/assets/i18n/{lang}.json</code>.
 */
function createTranslateLoader(http: HttpClient): TranslateLoader {
  return new TranslateHttpLoader(http, './assets/i18n/', '.json');
}

export const appConfig: ApplicationConfig = {
  providers: [
    provideRouter(routes),
    // Interceptors run in order: JWT first, then Accept-Language.
    provideHttpClient(withInterceptors([jwtInterceptor, acceptLanguageInterceptor])),
    importProvidersFrom(
      TranslateModule.forRoot({
        loader: {
          provide: TranslateLoader,
          useFactory: createTranslateLoader,
          deps: [HttpClient],
        },
        fallbackLang: 'vi',
      })
    ),
    // Initialize language on startup so the first render is already localized.
    provideAppInitializer(() => {
      inject(LanguageService).init();
    }),
  ],
};
