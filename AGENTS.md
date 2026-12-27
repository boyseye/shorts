# Repository Guidelines

## Project Structure and Local Development

The Python service and FFmpeg editor live in `studio.py`. The Korean web interface lives in `studio.html`. See `README.md` for dependencies. Run `python3 studio.py` and open the local address it prints. Verify edits by rendering a short sample and playing the downloaded MP4.

## Publishing HTML to GitHub Pages

A request to create an HTML file also includes publishing it to the shared GitHub Pages index.

1. Create the requested file and open it locally in a browser. Check that its content renders and that any linked assets load.
2. Check the user's sign-in status on the GitHub website. If sign-in is required, open the login page, guide the user through signing in, and resume once they finish.
3. Locate the HTML repository and its existing index. If several repositories are plausible, ask the user to identify the target before uploading.
4. Upload the file and add its title and link to the index, following the surrounding entries. After Pages publishes the update, open the public index and follow the new link. Include the public index URL in the completion message.

## Deploying to a Domain

For a domain deployment request, use the domain supplied by the user. Otherwise, inspect the project's deployment configuration and documentation. Confirm any unresolved target domain or environment with the user before deploying.

Validate the changes, commit the source and configuration needed for the release, and follow the target repository's branch and pull request process. Push to GitHub and run the project pipeline. Track the Docker image build and deployment for that commit. If a stage fails, inspect its logs, fix issues within scope, and rerun it.

Verify the requested change on the live domain. Report the domain URL and a link to the commit or deployment run. If access or configuration blocks progress, identify the completed stage and the action needed to resume.
