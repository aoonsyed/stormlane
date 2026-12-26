# Deploy guide

Pick one way. Both end with a public GitHub repo and a live app.

## Way 1: one command

1. Install [Git](https://git-scm.com/downloads), [GitHub CLI](https://cli.github.com) and [Node.js](https://nodejs.org).
2. Unzip the project, open **Git Bash** in the `stormlane` folder and run `bash deploy.sh`
3. Sign in to GitHub and Vercel when the browser opens, and accept the default answers.

## Way 2: in the browser

1. On GitHub choose **New repository**, name it `stormlane`, choose **Public**, leave everything else empty, create it.
2. In Git Bash, inside the `stormlane` folder:

   ```bash
   git init -b main
   git add -A
   git commit -m "Weather aware truck routing with React and Django"
   git remote add origin https://github.com/YOUR_USERNAME/stormlane.git
   git push -u origin main
   ```

3. On [vercel.com/new](https://vercel.com/new) import the repo. Change nothing, `vercel.json` has the settings. Press **Deploy**.

## Check it

1. Open `https://YOUR_APP.vercel.app/api/health/services`. `app_can_plan_trips` must be `true`.
   One service may be down as long as its backup is up.
2. Open the app and compare Chicago to Denver. You should see three routes and the coloured heatmap.
3. Tick **Simulate a storm** and compare again.

## If something is wrong

| You see | Do this |
| --- | --- |
| "Bad Request (400)" | You use your own domain. Add it to `DJANGO_ALLOWED_HOSTS` in Vercel, Settings, Environment Variables, then redeploy. |
| `weather` says the limit is used up | Nothing. The app uses MET Norway. For the main service, add a paid `OPEN_METEO_API_KEY`. |
| `truck_routing` is down | Nothing. The app uses general road routes and says so. Try again later. |
| Vercel asks for a login on the live link | Vercel, Settings, Deployment Protection, turn off Vercel Authentication for production. |
| Build failed | Send the last 30 lines of the build log to whoever is helping you. |
